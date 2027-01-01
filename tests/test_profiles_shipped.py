from datetime import date
from pathlib import Path

from humanagain.profile import load_profile

ROOT = Path(__file__).resolve().parents[1]


def test_ko_blog_profile_loads():
    p = load_profile(ROOT / "profiles" / "ko-blog")
    assert p.name == "ko-blog" and p.language == "ko" and p.register == "personal-essay"
    assert p.cutoff == date(2021, 12, 31) and p.aggression == "medium"
    assert p.sources[0].license == "own"
    assert p.rules.thresholds.em_dash_max_count == 0
    assert p.rules.thresholds.filler_ratio_max == 0.015
    assert any(t.pattern == "사실\\s+" for t in p.rules.trim)


def test_en_blog_profile_loads():
    p = load_profile(ROOT / "profiles" / "en-blog")
    assert p.name == "en-blog" and p.language == "en"
    assert p.rules.thresholds.em_dash_max_count == 0
    assert any(t.pattern == "\\bactually\\s+" for t in p.rules.trim)
    assert any("delve" in b.pattern for b in p.rules.banned)


def test_ko_techblog_profile_loads():
    p = load_profile(ROOT / "profiles" / "ko-techblog")
    assert p.name == "ko-techblog" and p.language == "ko" and p.register == "explainer"
    assert p.sources[0].license == "licensed"
    assert p.cutoff == date(2021, 12, 31)
    assert p.rules.thresholds.em_dash_max_count == 0
    assert p.rules.thresholds.bullet_symmetry_cv_max == 0.08


def test_ko_note_profile_loads():
    p = load_profile(ROOT / "profiles" / "ko-note")
    assert p.name == "ko-note" and p.language == "ko" and p.register == "note"
    assert list(p.rules.endings) == ["음", "함", "됨", "임"]
    assert any("습니다" in b.pattern for b in p.rules.banned)


def test_ko_demo_profile_has_committed_public_domain_corpus():
    from humanagain.corpus import load_corpus

    p = load_profile(ROOT / "src" / "humanagain" / "profiles" / "ko-demo")
    assert p.name == "ko-demo" and p.language == "ko"
    assert p.sources[0].license == "public-domain"
    docs = load_corpus(p)
    assert len(docs) == 5
    assert all(d.license == "public-domain" and d.year <= 1928 for d in docs)


def test_en_demo_profile_has_committed_public_domain_corpus():
    from humanagain.corpus import load_corpus

    p = load_profile(ROOT / "src" / "humanagain" / "profiles" / "en-demo")
    assert p.name == "en-demo" and p.language == "en"
    assert p.sources[0].license == "public-domain"
    docs = load_corpus(p)
    assert len(docs) == 4
    assert all(d.license == "public-domain" and d.language == "en" for d in docs)


def test_extra_profile_skeletons_load():
    book = load_profile(ROOT / "profiles" / "ko-book")
    assert book.name == "ko-book" and book.register == "book"
    business = load_profile(ROOT / "profiles" / "ko-business")
    assert business.name == "ko-business" and business.register == "business"
    assert business.aggression == "low"
    en_note = load_profile(ROOT / "profiles" / "en-note")
    assert en_note.name == "en-note" and en_note.language == "en" and en_note.register == "note"
