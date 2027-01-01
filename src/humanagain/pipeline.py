import os
from dataclasses import asdict, dataclass, replace

from humanagain.controller import Controller, RewriteConfig
from humanagain.corpus import CorpusError
from humanagain.critic.base import Critic
from humanagain.critic.faithfulness import FaithfulnessJudge
from humanagain.critic.learned import load_active_critic
from humanagain.critic.rule import RuleCritic
from humanagain.embeddings import EmbeddingProvider, embedder_from_env
from humanagain.models import PROSE_KINDS, Block, Document, Paragraph
from humanagain.opencode_config import active_opencode_model_spec, resolve_opencode_model
from humanagain.profile import Profile
from humanagain.providers import (
    LLMProvider,
    OpenAICompatibleProvider,
    ProviderError,
    provider_from_env,
)
from humanagain.report import ParagraphReport, Report
from humanagain.retriever import ExemplarIndex, load_or_build_index
from humanagain.rewriter import Rewriter
from humanagain.splitter import render_document, split_document, split_paragraph
from humanagain.trim import TrimEdit, apply_rule_trim


@dataclass
class PipelineDeps:
    provider: LLMProvider
    embedder: EmbeddingProvider
    model: str
    judge: FaithfulnessJudge | None = None
    learned_critic: Critic | None = None


class Pipeline:
    def __init__(self, profile: Profile, deps: PipelineDeps, config: RewriteConfig | None = None):
        self.profile = profile
        self.deps = deps
        self.config = config if config is not None else RewriteConfig()

    def rewrite_text(self, text: str) -> Report:
        doc = split_document(text)
        aggression = self.config.aggression or self.profile.aggression

        doc_notes: list[str] = []
        seen_paras: dict[str, int] = {}
        items: list[tuple[int, Block]] = []
        for idx, block in enumerate(doc.blocks):
            if block.kind == "paragraph":
                norm = " ".join(block.text.split())
                if norm in seen_paras:
                    doc_notes.append(
                        f"block {idx}: 중복 문단 제거 (block {seen_paras[norm]}와 동일)"
                    )
                    continue
                seen_paras[norm] = idx
            items.append((idx, block))

        openers: dict[str, list[int]] = {}
        for idx, block in items:
            if block.kind == "paragraph" and block.paragraph and block.paragraph.sentences:
                tokens = block.paragraph.sentences[0].text.split()
                token = tokens[0].lower().strip(".,!?…\"'()[]{}") if tokens else ""
                if token:
                    openers.setdefault(token, []).append(idx)
        doc_feedback: dict[int, list[str]] = {}
        for token, block_idxs in openers.items():
            if len(block_idxs) >= 3:
                note = f"문단 시작 표현이 반복됩니다: '{token}' ({len(block_idxs)}개 문단)"
                doc_notes.append(note)
                for i in block_idxs:
                    doc_feedback.setdefault(i, []).append(note)

        prepared: dict[int, Paragraph | None] = {}
        trim_by_block: dict[int, list[TrimEdit]] = {}
        all_trim_edits: list[TrimEdit] = []
        for idx, block in items:
            if block.kind in PROSE_KINDS and block.paragraph is not None:
                trimmed, edits = apply_rule_trim(
                    block.text,
                    self.profile.rules.trim,
                    aggression,
                    block.paragraph.protected,
                )
                prepared[idx] = split_paragraph(trimmed)
                trim_by_block[idx] = edits
                all_trim_edits.extend(edits)
            else:
                prepared[idx] = None

        has_prose = any(p is not None for p in prepared.values())
        controller: Controller | None = None
        exemplar_count = 0
        if has_prose:
            try:
                index = load_or_build_index(self.profile, self.deps.embedder)
            except CorpusError:
                index = ExemplarIndex([], self.deps.embedder)
            exemplar_count = len(index.exemplars)
            controller = Controller(
                rewriter=Rewriter(self.deps.provider, self.deps.model),
                rule_critic=RuleCritic(self.profile),
                profile=self.profile,
                config=self.config,
                index=index,
                learned_critic=self.deps.learned_critic if self.config.use_learned else None,
                judge=self.deps.judge,
            )

        final_blocks: list[Block] = []
        para_reports: list[ParagraphReport] = []
        specificity_warnings: list[str] = []
        for idx, block in items:
            para = prepared.get(idx)
            if para is None or controller is None:
                final_blocks.append(block)
                continue
            outcome = controller.process_paragraph(
                idx, para, block_kind=block.kind,
                extra_feedback=tuple(doc_feedback.get(idx, ())),
            )
            final_blocks.append(Block(
                kind=block.kind,
                text=outcome.final,
                paragraph=split_paragraph(outcome.final) if block.kind in PROSE_KINDS else None,
            ))
            edits = trim_by_block.get(idx, [])
            para_reports.append(ParagraphReport(
                block_index=idx,
                kind=block.kind,
                original=block.text,
                final=outcome.final,
                rounds=outcome.rounds,
                passed=outcome.passed,
                score=outcome.score,
                rolled_back=outcome.rolled_back,
                remaining_findings=list(outcome.remaining_findings),
                trim_edits=list(edits),
            ))
            for f in outcome.remaining_findings:
                if f.type == "no_concrete_detail":
                    specificity_warnings.append(f"block {idx}: {f.message}")

        final_text = render_document(Document(language=doc.language, blocks=final_blocks))
        return Report(
            profile=self.profile.name,
            language=doc.language,
            mode=self.config.mode,
            config=asdict(self.config),
            original=text,
            final=final_text,
            paragraphs=para_reports,
            trim_edits=all_trim_edits,
            specificity_warnings=specificity_warnings,
            document_notes=doc_notes,
            meta={
                "model": self.deps.model,
                "rounds_total": sum(p.rounds for p in para_reports),
                "paragraphs": len(para_reports),
                "passed": sum(1 for p in para_reports if p.passed),
                "rolled_back": sum(1 for p in para_reports if p.rolled_back),
                "exemplar_count": exemplar_count,
                "retrieval": "exemplars" if exemplar_count else "empty",
                "learned_critic": bool(self.config.use_learned and self.deps.learned_critic is not None),
            },
        )


def resolve_provider_and_model(model: str | None = None) -> tuple[LLMProvider, str]:
    if model:
        resolved = resolve_opencode_model(model)
        provider: LLMProvider = OpenAICompatibleProvider(
            resolved.base_url, resolved.api_key, model=resolved.model
        )
        return provider, resolved.model
    try:
        return provider_from_env(), os.environ.get("HUMANAGAIN_LLM_MODEL", "")
    except ProviderError:
        spec = active_opencode_model_spec()
        if not spec:
            raise
        resolved = resolve_opencode_model(spec)
        provider = OpenAICompatibleProvider(
            resolved.base_url, resolved.api_key, model=resolved.model
        )
        return provider, resolved.model


def build_pipeline_from_env(
    profile: Profile,
    config: RewriteConfig,
    model: str | None = None,
) -> Pipeline:
    embedder = embedder_from_env()
    provider, model_name = resolve_provider_and_model(model)
    learned = load_active_critic(profile, embedder)
    if learned is not None:
        config = replace(config, use_learned=True)
    judge = None
    env_judge = os.environ.get("HUMANAGAIN_FAITHFULNESS_JUDGE", "").strip().lower() in ("1", "true", "yes", "on")
    if env_judge or profile.judge:
        judge = FaithfulnessJudge(provider, model_name)
    deps = PipelineDeps(
        provider=provider,
        embedder=embedder,
        model=model_name,
        judge=judge,
        learned_critic=learned,
    )
    return Pipeline(profile, deps, config)
