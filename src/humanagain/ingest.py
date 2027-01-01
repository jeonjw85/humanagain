import hashlib
import html as htmllib
import re
from dataclasses import dataclass
from datetime import timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Sequence

import httpx

from humanagain.corpus import _split_frontmatter
from humanagain.profile import LICENSES, Profile, ProfileError, load_profile

DEFAULT_UA = "Mozilla/5.0 (compatible; humanagain-ingest/0.1)"
CONTENT_KEYWORDS = (
    "post-content-body",
    "entry-content",
    "post-content",
    "article-content",
    "article-body",
    "content-body",
    "post-body",
    "markdown-body",
)
HEADINGS = {"h1": "##", "h2": "##", "h3": "###", "h4": "###", "h5": "####", "h6": "####"}


@dataclass
class IngestResult:
    written: int = 0
    skipped_existing: int = 0
    skipped_cutoff: int = 0
    skipped_empty: int = 0
    errors: int = 0


@dataclass(frozen=True)
class FeedItem:
    title: str
    link: str
    date: str
    content: str


def fetch_url(url: str) -> str:
    headers = {"User-Agent": DEFAULT_UA}
    with httpx.Client(follow_redirects=True, timeout=30.0, headers=headers) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.text


def _profile(obj: Path | Profile) -> Profile:
    return obj if isinstance(obj, Profile) else load_profile(Path(obj))


def extract_title(html: str) -> str:
    m = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', html, re.I)
    if m:
        return htmllib.unescape(m.group(1)).strip()
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    if not m:
        return ""
    title = htmllib.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()
    title = re.split(r"\s+[|\-]\s+", title)[0].strip()
    return title


def _normalize_date(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    m = re.search(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})", value)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return ""


def _parse_date(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    iso = _normalize_date(value)
    if iso:
        return iso
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc)
        return dt.date().isoformat()
    except (TypeError, ValueError):
        return ""


def extract_published_date(html: str) -> str:
    patterns = (
        r'<meta[^>]+property="article:published_time"[^>]+content="([^"]+)"',
        r'<meta[^>]+name="article:published_time"[^>]+content="([^"]+)"',
        r'<meta[^>]+name="date"[^>]+content="([^"]+)"',
        r'"datePublished"\s*:\s*"([^"]+)"',
        r'<time[^>]+datetime="([^"]+)"',
    )
    for pat in patterns:
        m = re.search(pat, html, re.I)
        if m:
            d = _normalize_date(htmllib.unescape(m.group(1)))
            if d:
                return d
    return ""


class _BodyParser(HTMLParser):
    BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "li", "td", "th", "figcaption"}
    SKIP_TAGS = {"script", "style", "pre", "svg", "noscript", "nav", "header", "footer", "aside", "form", "button", "select"}

    def __init__(self, require_container: bool):
        super().__init__(convert_charrefs=True)
        self.require_container = require_container
        self.found = not require_container
        self.done = False
        self.depth = 0
        self.target_tag = ""
        self.skip_depth = 0
        self.blocks: list[tuple[str, str]] = []
        self.buf: list[str] = []
        self.current_tag: str | None = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if not self.found:
            cls = (attrs.get("class", "") + " " + attrs.get("id", "")).lower()
            if tag in ("div", "article", "main", "section") and any(k in cls for k in CONTENT_KEYWORDS):
                self.found = True
                self.depth = 1
                self.target_tag = tag
            return
        if self.done:
            return
        if self.require_container and tag == self.target_tag:
            self.depth += 1
        if tag in self.SKIP_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag == "br":
            self.buf.append(" ")
        elif tag in self.BLOCK_TAGS:
            self.flush()
            self.current_tag = tag

    def handle_endtag(self, tag):
        if not self.found or self.done:
            return
        if tag in self.SKIP_TAGS and self.skip_depth:
            self.skip_depth -= 1
            return
        if self.skip_depth:
            return
        if tag in self.BLOCK_TAGS:
            self.flush()
            self.current_tag = None
        if self.require_container and tag == self.target_tag:
            self.depth -= 1
            if self.depth <= 0:
                self.flush()
                self.done = True

    def handle_data(self, data):
        if not self.found or self.done or self.skip_depth:
            return
        self.buf.append(data)

    def flush(self):
        text = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        self.buf = []
        if not text:
            return
        tag = self.current_tag or "p"
        if tag in HEADINGS:
            self.blocks.append(("heading", HEADINGS[tag] + " " + text))
        elif tag == "li":
            self.blocks.append(("li", text))
        else:
            self.blocks.append(("p", text))


def extract_blocks(html: str) -> list[tuple[str, str]]:
    for require in (True, False):
        parser = _BodyParser(require_container=require)
        try:
            parser.feed(html)
            parser.close()
        except Exception:
            continue
        parser.flush()
        if parser.blocks:
            return parser.blocks
    return []


def render_blocks(blocks: Sequence[tuple[str, str]]) -> str:
    out: list[str] = []
    li_buf: list[str] = []

    def flush_li() -> None:
        if li_buf:
            out.append("\n".join("- " + x for x in li_buf))
            li_buf.clear()

    for kind, text in blocks:
        if kind == "li":
            li_buf.append(text)
            continue
        flush_li()
        out.append(text)
    flush_li()
    return "\n\n".join(out)


def parse_sitemap(xml: str) -> list[str]:
    urls: list[str] = []
    for m in re.finditer(r"<loc>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</loc>", xml, re.S):
        url = htmllib.unescape(m.group(1).strip())
        if url:
            urls.append(url)
    return urls


def _tag_text(block: str, tag: str) -> str:
    m = re.search(rf"<{re.escape(tag)}\b[^>]*>(.*?)</{re.escape(tag)}>", block, re.S | re.I)
    if not m:
        return ""
    raw = m.group(1)
    cdata = re.search(r"<!\[CDATA\[(.*?)\]\]>", raw, re.S)
    if cdata:
        raw = cdata.group(1)
    text = htmllib.unescape(re.sub(r"<[^>]+>", " ", raw))
    return re.sub(r"\s+", " ", text).strip()


def _tag_html(block: str, tag: str) -> str:
    m = re.search(rf"<{re.escape(tag)}\b[^>]*>(.*?)</{re.escape(tag)}>", block, re.S | re.I)
    if not m:
        return ""
    raw = m.group(1).strip()
    cdata = re.search(r"<!\[CDATA\[(.*?)\]\]>", raw, re.S)
    if cdata:
        return cdata.group(1).strip()
    if "<" in raw:
        return raw
    return htmllib.unescape(raw)


def parse_feed(xml: str) -> list[FeedItem]:
    items: list[FeedItem] = []
    for m in re.finditer(r"<item\b.*?</item>", xml, re.S | re.I):
        block = m.group(0)
        content = _tag_html(block, "content:encoded") or _tag_html(block, "description")
        items.append(FeedItem(
            title=_tag_text(block, "title"),
            link=_tag_text(block, "link"),
            date=_parse_date(_tag_text(block, "pubDate") or _tag_text(block, "dc:date")),
            content=content,
        ))
    if items:
        return items
    for m in re.finditer(r"<entry\b.*?</entry>", xml, re.S | re.I):
        block = m.group(0)
        link_m = re.search(r'<link[^>]*href="([^"]+)"', block, re.I)
        link = htmllib.unescape(link_m.group(1)) if link_m else _tag_text(block, "id")
        content = _tag_html(block, "content") or _tag_html(block, "summary")
        items.append(FeedItem(
            title=_tag_text(block, "title"),
            link=link,
            date=_parse_date(_tag_text(block, "published") or _tag_text(block, "updated")),
            content=content,
        ))
    return items


def _too_new(date: str, year: str | None, cutoff_year: int) -> bool:
    y = int(year) if year and str(year).isdigit() else (int(date[:4]) if date[:4].isdigit() else None)
    return y is not None and y > cutoff_year


def _write_doc(
    profile: Profile,
    filename: str,
    *,
    title: str,
    year: str | None,
    date: str,
    source: str,
    license: str,
    body: str,
    overwrite: bool,
) -> str:
    corpus = profile.root / "corpus"
    corpus.mkdir(parents=True, exist_ok=True)
    path = corpus / filename
    if path.exists() and not overwrite:
        return "existing"
    safe_title = title.replace('"', "'")
    lines = ["---", f'title: "{safe_title}"']
    if year:
        lines.append(f"year: {year}")
    if date:
        lines.append(f"date: {date}")
    lines += [f"source: {source}", f"license: {license}", "---", "", body.strip(), ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    return "written"


def _validate_license(license: str) -> None:
    if license not in LICENSES:
        raise ProfileError(f"invalid license: {license!r}")


def ingest_urls(
    profile_dir: Path | Profile,
    urls: Sequence[str],
    *,
    license: str,
    fetch: Callable[[str], str] = fetch_url,
    max_items: int | None = None,
    overwrite: bool = False,
) -> IngestResult:
    _validate_license(license)
    profile = _profile(profile_dir)
    result = IngestResult()
    processed = 0
    for url in urls:
        if max_items is not None and processed >= max_items:
            break
        processed += 1
        try:
            html = fetch(url)
        except Exception:
            result.errors += 1
            continue
        date = extract_published_date(html)
        if _too_new(date, None, profile.cutoff.year):
            result.skipped_cutoff += 1
            continue
        body = render_blocks(extract_blocks(html))
        if not body.strip():
            result.skipped_empty += 1
            continue
        title = extract_title(html) or url
        name = f"ingest-{date or 'undated'}-{hashlib.sha1(url.encode()).hexdigest()[:8]}.md"
        status = _write_doc(
            profile, name,
            title=title, year=(date[:4] if date else None), date=date,
            source=url, license=license, body=body, overwrite=overwrite,
        )
        if status == "written":
            result.written += 1
        else:
            result.skipped_existing += 1
    return result


def ingest_local(
    profile_dir: Path | Profile,
    source: Path | str,
    *,
    license: str,
    overwrite: bool = False,
) -> IngestResult:
    _validate_license(license)
    profile = _profile(profile_dir)
    result = IngestResult()
    root = Path(source)
    if root.is_file():
        files = [root]
        base = root.parent
    else:
        base = root
        files = sorted(
            p for p in root.rglob("*")
            if p.is_file() and p.suffix.lower() in (".md", ".txt", ".html", ".htm")
        )
    for path in files:
        suffix = path.suffix.lower()
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            result.errors += 1
            continue
        if suffix in (".html", ".htm"):
            title = extract_title(raw) or path.stem
            date = extract_published_date(raw)
            year = date[:4] if date else None
            body = render_blocks(extract_blocks(raw))
        else:
            meta, text = _split_frontmatter(raw)
            meta = meta if isinstance(meta, dict) else {}
            title = str(meta.get("title") or path.stem)
            date_raw = str(meta.get("date") or "")
            date = _normalize_date(date_raw)
            year_raw = meta.get("year")
            year = str(year_raw) if year_raw is not None else (date[:4] if date else None)
            body = text.strip()
        if _too_new(date, year, profile.cutoff.year):
            result.skipped_cutoff += 1
            continue
        if not body.strip():
            result.skipped_empty += 1
            continue
        rel = path.relative_to(base).as_posix().replace("/", "-")
        name = f"ingest-{rel}.md"
        status = _write_doc(
            profile, name,
            title=title, year=year, date=date,
            source=str(path), license=license, body=body, overwrite=overwrite,
        )
        if status == "written":
            result.written += 1
        else:
            result.skipped_existing += 1
    return result


def ingest_source(
    profile_dir: Path | Profile,
    source: Path | str,
    *,
    license: str,
    max_items: int | None = None,
    overwrite: bool = False,
    fetch: Callable[[str], str] = fetch_url,
) -> IngestResult:
    _validate_license(license)
    profile = _profile(profile_dir)
    local = Path(str(source))
    if local.exists():
        return ingest_local(profile, local, license=license, overwrite=overwrite)

    src = str(source)
    try:
        first = fetch(src)
    except Exception:
        return IngestResult(errors=1)
    head = first.lstrip()[:500].lower()
    if "<sitemapindex" in head or "<urlset" in head:
        locs = parse_sitemap(first)
        extra_errors = 0
        if "<sitemapindex" in head:
            posts = [l for l in locs if "post" in l.lower()]
            targets = posts or locs
            urls: list[str] = []
            for loc in targets:
                try:
                    urls.extend(parse_sitemap(fetch(loc)))
                except Exception:
                    extra_errors += 1
        else:
            urls = locs
        seen: set[str] = set()
        ordered = [u for u in urls if not (u in seen or seen.add(u))]
        result = ingest_urls(
            profile, ordered, license=license, fetch=fetch,
            max_items=max_items, overwrite=overwrite,
        )
        result.errors += extra_errors
        return result

    if "<rss" in head or "<feed" in head:
        items = parse_feed(first)
        result = IngestResult()
        for item in (items[:max_items] if max_items is not None else items):
            if _too_new(item.date, None, profile.cutoff.year):
                result.skipped_cutoff += 1
                continue
            title = item.title
            date = item.date
            html = item.content
            body = render_blocks(extract_blocks(html)) if html else ""
            if not body.strip() and item.link:
                try:
                    page = fetch(item.link)
                except Exception:
                    result.errors += 1
                    continue
                title = title or extract_title(page)
                date = date or extract_published_date(page)
                body = render_blocks(extract_blocks(page))
            if not body.strip():
                result.skipped_empty += 1
                continue
            key = item.link or item.title
            name = f"ingest-{date or 'undated'}-{hashlib.sha1(key.encode()).hexdigest()[:8]}.md"
            status = _write_doc(
                profile, name,
                title=title or key, year=(date[:4] if date else None), date=date,
                source=item.link or src, license=license, body=body, overwrite=overwrite,
            )
            if status == "written":
                result.written += 1
            else:
                result.skipped_existing += 1
        return result

    def single_fetch(url: str) -> str:
        return first if url == src else fetch(url)

    return ingest_urls(
        profile, [src], license=license, fetch=single_fetch,
        max_items=1, overwrite=overwrite,
    )
