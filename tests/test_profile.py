from datetime import date

import pytest

from humanagain.profile import ProfileError, load_base_rules, load_profile, resolve_profile
from tests.factories import write_profile


def test_base_rules_content():
    ko = load_base_rules("ko")
    en = load_base_rules("en")
    assert any(b.pattern == "결론적으로" and b.severity == "hard" for b in ko.banned)
    assert any("delve" in b.pattern for b in en.banned)
    assert any(t.pattern.startswith("매우") for t in ko.trim)


def test_load_profile_defaults_and_overrides(tmp_path):
    write_profile(tmp_path, rules_yaml="""
thresholds:
  em_dash_max_count: 3
  filler_ratio_max: 0.01
trim:
  - pattern: "그러나\\\\s+"
    replacement: ""
    aggression: high
    reason: "x"
""")
    p = load_profile(tmp_path)
    assert p.name == "test" and p.language == "ko" and p.aggression == "medium"
    assert p.cutoff == date(2021, 12, 31)
    assert p.style is None
    assert p.rules.thresholds.em_dash_max_count == 3
    assert p.rules.thresholds.ellipsis_max_count == 1          # base 유지
    assert len([t for t in p.rules.trim if "그러나" in t.pattern]) == 1
    assert len(p.rules.trim) == len(load_base_rules("ko").trim) + 1


def test_missing_license_raises(tmp_path):
    write_profile(tmp_path, sources=[{"path": "corpus/**/*", "years": [2010, 2021]}])
    with pytest.raises(ProfileError):
        load_profile(tmp_path)


def test_style_json_loaded(tmp_path):
    write_profile(tmp_path, style={"sentence_len_stdev": {"p10": 2.5}})
    p = load_profile(tmp_path)
    assert p.style.get_path("sentence_len_stdev.p10") == 2.5
    assert p.style.get_path("missing.key") is None


def test_resolve_profile(tmp_path):
    assert resolve_profile(str(tmp_path)) == tmp_path
    with pytest.raises(ProfileError):
        resolve_profile("no-such-profile")


def test_faithfulness_judge_profile_flag(tmp_path):
    write_profile(tmp_path, judge=True)
    assert load_profile(tmp_path).judge is True
    other = tmp_path / "other"
    write_profile(other)
    assert load_profile(other).judge is False


def test_invalid_rule_yaml_raises_profile_error(tmp_path):
    bad_regex = tmp_path / "bad_regex"
    write_profile(bad_regex, rules_yaml='banned:\n  - pattern: "("\n    severity: hard\n')
    with pytest.raises(ProfileError):
        load_profile(bad_regex)

    null_threshold = tmp_path / "null_threshold"
    write_profile(null_threshold, rules_yaml="thresholds:\n  em_dash_max_count: null\n")
    with pytest.raises(ProfileError):
        load_profile(null_threshold)

    missing_pattern = tmp_path / "missing_pattern"
    write_profile(missing_pattern, rules_yaml="banned:\n  - hint: x\n")
    with pytest.raises(ProfileError):
        load_profile(missing_pattern)

    bad_trim = tmp_path / "bad_trim"
    write_profile(bad_trim, rules_yaml="trim:\n  - pattern: '[unclosed'\n")
    with pytest.raises(ProfileError):
        load_profile(bad_trim)


def test_resolve_builtin_demo_profile_copies_to_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("HUMANAGAIN_CACHE_DIR", str(tmp_path / "cache"))
    path = resolve_profile("ko-demo")
    assert path == tmp_path / "cache" / "profiles" / "ko-demo"
    assert (path / "profile.yaml").is_file()
    assert (path / "corpus").is_dir()
    assert (path / ".source_version").read_text(encoding="utf-8").strip()
    assert resolve_profile("ko-demo") == path
    assert load_profile(path).name == "ko-demo"
