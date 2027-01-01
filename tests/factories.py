import json
from pathlib import Path

import yaml


def write_profile(
    root: Path,
    *,
    name: str = "test",
    language: str = "ko",
    register: str = "personal-essay",
    cutoff: str = "2021-12-31",
    aggression: str = "medium",
    sources: list[dict] | None = None,
    rules_yaml: str = "",
    style: dict | None = None,
    judge: bool = False,
) -> Path:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    if sources is None:
        sources = [{"path": "corpus/**/*", "license": "own", "years": [2000, 2021]}]
    data = {
        "name": name,
        "language": language,
        "register": register,
        "cutoff": cutoff,
        "aggression": aggression,
        "sources": sources,
    }
    if judge:
        data["faithfulness_judge"] = True
    (root / "profile.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    if rules_yaml:
        (root / "rules.yaml").write_text(rules_yaml, encoding="utf-8")
    if style is not None:
        (root / "style.json").write_text(json.dumps(style, ensure_ascii=False), encoding="utf-8")
    return root


def write_corpus_file(root: Path, rel: str, text: str) -> Path:
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path
