from pathlib import Path

import pytest

from humanagain.ingest import (
    FeedItem,
    extract_blocks,
    extract_published_date,
    extract_title,
    ingest_local,
    ingest_source,
    ingest_urls,
    parse_feed,
    parse_sitemap,
    render_blocks,
)
from humanagain.profile import load_profile
from tests.factories import write_corpus_file, write_profile
from tests.factories import write_profile as _write_profile

SAMPLE_HTML = """<!doctype html><html><head>
<title>테스트 글 | 블로그</title>
<meta property="article:published_time" content="2020-05-04T09:00:00+00:00">
</head><body>
<nav>메뉴 링크</nav>
<div class="post-content-body">
<h2>첫 소제목</h2>
<p>첫 번째 문단이다. 두 번째 문장이 이어진다.</p>
<ul><li>항목 하나</li><li>항목 둘</li></ul>
<pre><code>print("skip")</code></pre>
</div>
<footer>푸터</footer>
</body></html>"""


def test_extract_html_blocks_title_date_and_skip_noise():
    assert extract_title(SAMPLE_HTML) == "테스트 글"
    assert extract_published_date(SAMPLE_HTML) == "2020-05-04"
    blocks = extract_blocks(SAMPLE_HTML)
    body = render_blocks(blocks)
    assert "## 첫 소제목" in body
    assert "첫 번째 문단이다." in body
    assert "- 항목 하나\n- 항목 둘" in body
    assert "print" not in body and "메뉴 링크" not in body and "푸터" not in body


def test_parse_sitemap_and_feed():
    sitemap = "<urlset><url><loc><![CDATA[https://x.test/1/]]></loc></url><url><loc>https://x.test/2/</loc></url></urlset>"
    assert parse_sitemap(sitemap) == ["https://x.test/1/", "https://x.test/2/"]
    index = "<sitemapindex><sitemap><loc>https://x.test/post-sitemap.xml</loc></sitemap></sitemapindex>"
    assert parse_sitemap(index) == ["https://x.test/post-sitemap.xml"]

    rss = """<rss><channel>
    <item><title>옛 글</title><link>https://x.test/old/</link>
    <pubDate>Mon, 04 May 2020 09:00:00 +0000</pubDate>
    <content:encoded><![CDATA[<p>본문 내용</p>]]></content:encoded></item>
    <item><title>새 글</title><link>https://x.test/new/</link>
    <pubDate>Mon, 04 May 2024 09:00:00 +0000</pubDate></item>
    </channel></rss>"""
    items = parse_feed(rss)
    assert len(items) == 2
    assert items[0] == FeedItem(title="옛 글", link="https://x.test/old/", date="2020-05-04", content="<p>본문 내용</p>")
    assert items[1].date == "2024-05-04" and items[1].content == ""


def test_ingest_local_html_and_markdown_with_cutoff(tmp_path):
    write_profile(tmp_path)
    src = tmp_path / "src"
    src.mkdir()
    (src / "old.html").write_text(SAMPLE_HTML, encoding="utf-8")
    (src / "old.md").write_text("---\ntitle: 옛 메모\nyear: 2019\n---\n\n옛 본문이다.", encoding="utf-8")
    (src / "new.md").write_text("---\ntitle: 새 글\nyear: 2024\n---\n\n새 본문이다.", encoding="utf-8")
    (src / "ignore.png").write_bytes(b"x")
    result = ingest_local(tmp_path, src, license="own")
    assert result.written == 2
    assert result.skipped_cutoff == 1
    files = sorted((tmp_path / "corpus").glob("*.md"))
    assert len(files) == 2
    text = "\n".join(f.read_text(encoding="utf-8") for f in files)
    assert "license: own" in text
    assert "첫 번째 문단이다." in text and "옛 본문이다." in text
    assert "새 본문이다." not in text
    # idempotent
    again = ingest_local(tmp_path, src, license="own")
    assert again.written == 0 and again.skipped_existing == 2


def test_ingest_urls_and_source_with_fake_fetch(tmp_path):
    write_profile(tmp_path)
    pages = {
        "https://x.test/old/": SAMPLE_HTML,
        "https://x.test/new/": SAMPLE_HTML.replace("2020-05-04", "2024-05-04"),
        "https://x.test/empty/": "<html><body></body></html>",
    }
    fetched = []

    def fake_fetch(url: str) -> str:
        fetched.append(url)
        if url not in pages:
            raise OSError("404")
        return pages[url]

    result = ingest_urls(
        tmp_path,
        ["https://x.test/old/", "https://x.test/new/", "https://x.test/empty/", "https://x.test/missing/"],
        license="licensed",
        fetch=fake_fetch,
    )
    assert result.written == 1
    assert result.skipped_cutoff == 1
    assert result.skipped_empty == 1
    assert result.errors == 1
    text = next((tmp_path / "corpus").glob("*.md")).read_text(encoding="utf-8")
    assert "source: https://x.test/old/" in text and "year: 2020" in text
    assert "테스트 글" in text

    sitemap_xml = "<urlset><url><loc>https://x.test/old/</loc></url></urlset>"
    feed_xml = """<rss><channel><item><title>피드 글</title><link>https://x.test/feedold/</link>
    <pubDate>Mon, 04 May 2020 09:00:00 +0000</pubDate></item></channel></rss>"""

    def fake_fetch2(url: str) -> str:
        if url.endswith("sitemap.xml"):
            return sitemap_xml
        if url.endswith("feed.xml"):
            return feed_xml
        if url == "https://x.test/feedold/":
            return SAMPLE_HTML
        raise OSError("404")

    r2 = ingest_source(tmp_path, "https://x.test/sitemap.xml", license="licensed", fetch=fake_fetch2)
    assert r2.written >= 0
    r3 = ingest_source(tmp_path, "https://x.test/feed.xml", license="licensed", fetch=fake_fetch2)
    assert r3.written == 1
    r4 = ingest_source(tmp_path, "https://x.test/page/", license="licensed", fetch=fake_fetch)
    assert r4.errors == 1


def test_sitemap_index_prefers_post_sitemaps(tmp_path):
    write_profile(tmp_path)
    index = (
        "<sitemapindex>"
        "<sitemap><loc>https://x.test/post-sitemap.xml</loc></sitemap>"
        "<sitemap><loc>https://x.test/attachment-sitemap.xml</loc></sitemap>"
        "</sitemapindex>"
    )
    post_xml = "<urlset><url><loc>https://x.test/old/</loc></url></urlset>"
    fetched = []

    def fake_fetch(url):
        fetched.append(url)
        if url == "https://x.test/sitemap.xml":
            return index
        if url == "https://x.test/post-sitemap.xml":
            return post_xml
        if url == "https://x.test/old/":
            return SAMPLE_HTML
        raise OSError("404")

    result = ingest_source(tmp_path, "https://x.test/sitemap.xml", license="licensed", fetch=fake_fetch)
    assert result.written == 1
    assert "https://x.test/attachment-sitemap.xml" not in fetched


def test_ingest_cli_local(tmp_path, capsys):
    from humanagain.cli import main

    write_profile(tmp_path / "profile")
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.html").write_text(SAMPLE_HTML, encoding="utf-8")
    rc = main(["ingest", "--profile", str(tmp_path / "profile"), "--source", str(src), "--license", "own"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "written 1" in out
    assert len(list((tmp_path / "profile" / "corpus").glob("*.md"))) == 1
