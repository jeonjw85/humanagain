import os
import re
import shutil
from dataclasses import dataclass, field, fields, replace
from datetime import date
from pathlib import Path
from typing import Any, Literal

import yaml

from humanagain.models import Severity

RULES_DIR = Path(__file__).resolve().parent / "rules"
LICENSES = ("own", "public-domain", "permissive", "licensed")
AGGRESSIONS = ("low", "medium", "high")
_OPTIONAL_THRESHOLDS = {
    "sentence_len_stdev_min", "filler_ratio_max", "hedge_ratio_max", "opener_diversity_min",
    "contraction_ratio_min", "passive_ratio_max",
}
_INT_THRESHOLDS = {
    "em_dash_max_count", "ellipsis_max_count", "connector_repeat_max", "tricolon_max_count",
    "ending_mix_min_each", "middle_dot_max_count", "short_sentence_run_max",
}
_FLOAT_THRESHOLDS = {"bullet_symmetry_cv_max"}


class ProfileError(ValueError):
    pass


@dataclass(frozen=True)
class Source:
    path: str
    license: Literal["own", "public-domain", "permissive", "licensed"]
    years: tuple[int, int]


@dataclass(frozen=True)
class TrimRule:
    pattern: str
    replacement: str
    aggression: Literal["low", "medium", "high"]
    reason: str


@dataclass(frozen=True)
class BannedRule:
    pattern: str
    hint: str
    severity: Severity
    max_count: int = 0


@dataclass(frozen=True)
class Thresholds:
    sentence_len_stdev_min: float | None = None
    em_dash_max_count: int = 0
    ellipsis_max_count: int = 1
    filler_ratio_max: float | None = None
    hedge_ratio_max: float | None = None
    connector_repeat_max: int = 2
    bullet_symmetry_cv_max: float = 0.25
    opener_diversity_min: float | None = None
    tricolon_max_count: int = 1
    ending_mix_min_each: int = 2
    middle_dot_max_count: int = 0
    short_sentence_run_max: int = 3
    contraction_ratio_min: float | None = None
    passive_ratio_max: float | None = None


@dataclass(frozen=True)
class RulePack:
    banned: tuple[BannedRule, ...] = ()
    fillers: tuple[str, ...] = ()
    hedges: tuple[str, ...] = ()
    connectors: tuple[str, ...] = ()
    endings: tuple[str, ...] = ()
    thresholds: Thresholds = field(default_factory=Thresholds)
    trim: tuple[TrimRule, ...] = ()


@dataclass
class StyleStats:
    data: dict[str, Any]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StyleStats":
        return cls(data=data)

    def to_dict(self) -> dict[str, Any]:
        return self.data

    def get_path(self, dotted: str) -> float | None:
        node: Any = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return None
            node = node[part]
        if isinstance(node, bool) or not isinstance(node, (int, float)):
            return None
        return float(node)


@dataclass
class Profile:
    root: Path
    name: str
    language: Literal["ko", "en"]
    register: str
    cutoff: date
    aggression: Literal["low", "medium", "high"]
    sources: tuple[Source, ...]
    style: StyleStats | None
    rules: RulePack
    judge: bool = False


def _check_pattern(pattern: Any, context: str) -> None:
    if not isinstance(pattern, str) or not pattern:
        raise ProfileError(f"{context}: pattern must be a non-empty string")
    try:
        re.compile(pattern)
    except re.error as exc:
        raise ProfileError(f"{context}: invalid regex {pattern!r}: {exc}") from exc


def _validate_thresholds(th_data: dict[str, Any]) -> None:
    for key, value in th_data.items():
        if key not in _INT_THRESHOLDS and key not in _FLOAT_THRESHOLDS and key not in _OPTIONAL_THRESHOLDS:
            continue
        if value is None:
            if key not in _OPTIONAL_THRESHOLDS:
                raise ProfileError(f"thresholds.{key} cannot be null")
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ProfileError(f"thresholds.{key} must be a number")
        if key in _INT_THRESHOLDS and not isinstance(value, int):
            raise ProfileError(f"thresholds.{key} must be an integer")


def _parse_rulepack(data: dict[str, Any]) -> RulePack:
    banned_list: list[BannedRule] = []
    for b in (data.get("banned") or []):
        if not isinstance(b, dict):
            raise ProfileError("banned: each entry must be a mapping")
        _check_pattern(b.get("pattern"), "banned")
        severity = b.get("severity", "soft")
        if severity not in ("hard", "soft", "info"):
            raise ProfileError(f"banned: invalid severity {severity!r}")
        try:
            max_count = int(b.get("max_count", 0))
        except (TypeError, ValueError) as exc:
            raise ProfileError("banned: max_count must be an integer") from exc
        banned_list.append(BannedRule(
            pattern=b["pattern"],
            hint=str(b.get("hint", "")),
            severity=severity,
            max_count=max_count,
        ))
    trim_list: list[TrimRule] = []
    for t in (data.get("trim") or []):
        if not isinstance(t, dict):
            raise ProfileError("trim: each entry must be a mapping")
        _check_pattern(t.get("pattern"), "trim")
        aggression = t.get("aggression", "medium")
        if aggression not in AGGRESSIONS:
            raise ProfileError(f"trim: invalid aggression {aggression!r}")
        trim_list.append(TrimRule(
            pattern=t["pattern"],
            replacement=str(t.get("replacement", "")),
            aggression=aggression,
            reason=str(t.get("reason", "")),
        ))
    groups: dict[str, tuple[str, ...]] = {}
    for key in ("fillers", "hedges", "connectors"):
        values = tuple(data.get(key) or ())
        for pattern in values:
            _check_pattern(pattern, key)
        groups[key] = values
    endings = tuple(str(e) for e in (data.get("endings") or ()))
    th_names = {f.name for f in fields(Thresholds)}
    th_data = {k: v for k, v in (data.get("thresholds") or {}).items() if k in th_names}
    _validate_thresholds(th_data)
    return RulePack(
        banned=tuple(banned_list),
        fillers=groups["fillers"],
        hedges=groups["hedges"],
        connectors=groups["connectors"],
        endings=endings,
        thresholds=Thresholds(**th_data),
        trim=tuple(trim_list),
    )


def load_base_rules(language: str) -> RulePack:
    path = RULES_DIR / language / "base.yaml"
    if not path.exists():
        raise ProfileError(f"base rules not found for language: {language}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return _parse_rulepack(data)


def _merge_rules(base: RulePack, over: dict[str, Any]) -> RulePack:
    extra = _parse_rulepack(over)
    th_names = {f.name for f in fields(Thresholds)}
    th_over = {k: v for k, v in (over.get("thresholds") or {}).items() if k in th_names}
    _validate_thresholds(th_over)
    return RulePack(
        banned=base.banned + extra.banned,
        fillers=tuple(over["fillers"]) if "fillers" in over else base.fillers,
        hedges=tuple(over["hedges"]) if "hedges" in over else base.hedges,
        connectors=tuple(over["connectors"]) if "connectors" in over else base.connectors,
        endings=tuple(over["endings"]) if "endings" in over else base.endings,
        thresholds=replace(base.thresholds, **th_over) if th_over else base.thresholds,
        trim=base.trim + extra.trim,
    )


def _parse_sources(raw: Any) -> tuple[Source, ...]:
    if not isinstance(raw, list) or not raw:
        raise ProfileError("profile.yaml: sources must be a non-empty list")
    out: list[Source] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ProfileError("profile.yaml: each source must be a mapping")
        path = item.get("path")
        lic = item.get("license")
        years = item.get("years")
        if not isinstance(path, str) or not path:
            raise ProfileError("profile.yaml: source.path is required")
        if lic not in LICENSES:
            raise ProfileError(f"profile.yaml: invalid or missing license: {lic!r}")
        if not (isinstance(years, (list, tuple)) and len(years) == 2 and all(isinstance(y, int) for y in years)):
            raise ProfileError(f"profile.yaml: source.years must be [min, max] ints for {path}")
        out.append(Source(path=path, license=lic, years=(int(years[0]), int(years[1]))))
    return tuple(out)


def load_profile(profile_dir: Path) -> Profile:
    root = Path(profile_dir)
    meta_path = root / "profile.yaml"
    if not meta_path.exists():
        raise ProfileError(f"profile.yaml not found in {root}")
    data = yaml.safe_load(meta_path.read_text(encoding="utf-8")) or {}
    for key in ("name", "language", "register", "sources"):
        if key not in data:
            raise ProfileError(f"profile.yaml: missing required key {key!r}")
    language = data["language"]
    if language not in ("ko", "en"):
        raise ProfileError(f"profile.yaml: unsupported language {language!r}")
    aggression = data.get("aggression", "medium")
    if aggression not in AGGRESSIONS:
        raise ProfileError(f"profile.yaml: invalid aggression {aggression!r}")
    cutoff_raw = data.get("cutoff", "2021-12-31")
    try:
        cutoff = cutoff_raw if isinstance(cutoff_raw, date) else date.fromisoformat(str(cutoff_raw))
    except ValueError as exc:
        raise ProfileError(f"profile.yaml: invalid cutoff {cutoff_raw!r}") from exc

    rules = load_base_rules(language)
    rules_path = root / "rules.yaml"
    if rules_path.exists():
        over = yaml.safe_load(rules_path.read_text(encoding="utf-8")) or {}
        rules = _merge_rules(rules, over)

    style: StyleStats | None = None
    style_path = root / "style.json"
    if style_path.exists():
        import json

        style = StyleStats.from_dict(json.loads(style_path.read_text(encoding="utf-8")))

    return Profile(
        root=root,
        name=str(data["name"]),
        language=language,
        register=str(data["register"]),
        cutoff=cutoff,
        aggression=aggression,
        sources=_parse_sources(data["sources"]),
        style=style,
        rules=rules,
        judge=bool(data.get("faithfulness_judge", False)),
    )


def _builtin_profiles_dir() -> Path:
    return Path(__file__).resolve().parent / "profiles"


def _profile_cache_root() -> Path:
    env = os.environ.get("HUMANAGAIN_CACHE_DIR")
    if env:
        return Path(env)
    return Path.home() / ".cache" / "humanagain"


def resolve_profile(arg: str, profiles_root: Path = Path("profiles")) -> Path:
    direct = Path(arg)
    if direct.exists():
        return direct
    candidate = Path(profiles_root) / arg
    if candidate.exists():
        return candidate
    builtin = _builtin_profiles_dir() / arg
    if builtin.is_dir():
        from humanagain import __version__

        dest = _profile_cache_root() / "profiles" / arg
        marker = dest / ".source_version"
        if (
            not dest.exists()
            or not marker.exists()
            or marker.read_text(encoding="utf-8").strip() != __version__
        ):
            if dest.exists():
                shutil.rmtree(dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(builtin, dest)
            marker.write_text(__version__, encoding="utf-8")
        return dest
    raise ProfileError(f"profile not found: {arg}")
