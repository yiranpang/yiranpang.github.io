#!/usr/bin/env python3
"""Build yiranpang.github.io into ./dist using only the Python standard library.

    python build.py            build the site
    python build.py --serve    build, then preview at http://localhost:8000

Content lives in content/ (site.toml, papers.bib, citations.json, pages/*.html).
Files in static/ are copied to the site root unchanged.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit("build.py needs Python 3.11 or newer (it uses tomllib).")

import tomllib

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content"
STATIC = ROOT / "static"
DIST = ROOT / "dist"

NAV = [
    ("About", "/"),
    ("Publications", "/publications/"),
    ("Projects", "/projects/"),
    ("Teaching", "/teaching/"),
    ("Services", "/review/"),
]

# BibTeX fields that drive the site but do not belong in an exported citation.
SITE_ONLY_FIELDS = {
    "abbr", "abstract", "arxiv", "code", "dataset", "equal_contrib", "google_scholar_id",
    "highlight", "keywords", "selected", "topic", "website",
}

esc = html.escape


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def inline(text: str) -> str:
    """Escape text, then apply the small inline markup allowed in site.toml."""
    out = esc(text.strip(), quote=False)
    out = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: link(html.unescape(m[2]), m[1], escape=False), out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"\*(.+?)\*", r"<em>\1</em>", out)
    return out


def paragraphs(text: str) -> str:
    return "\n".join(f"<p>{inline(p)}</p>" for p in re.split(r"\n\s*\n", text.strip()) if p.strip())


def is_external(url: str) -> bool:
    return url.startswith(("http://", "https://"))


def link(url: str, label: str, cls: str = "", escape: bool = True) -> str:
    attrs = f' class="{cls}"' if cls else ""
    if is_external(url):
        attrs += ' target="_blank" rel="noopener"'
    return f'<a href="{esc(url)}"{attrs}>{esc(label, quote=False) if escape else label}</a>'


def month_year(stamp: str) -> str:
    """'2026-12' or '2026-12-06' -> 'December 2026'."""
    year, month = (int(x) for x in stamp.split("-")[:2])
    return f"{date(year, month, 1):%B} {year}"


# ---------------------------------------------------------------------------
# BibTeX
# ---------------------------------------------------------------------------

class BibError(Exception):
    pass


def _bib_value(text: str, pos: int) -> tuple[str, int]:
    """Read one field value starting at pos: {braced}, "quoted" or a bare word."""
    opener = text[pos]
    if opener in '{"':
        depth = 0
        for i in range(pos, len(text)):
            ch = text[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0 and opener == "{":
                    return text[pos + 1:i], i + 1
            elif ch == '"' and opener == '"' and depth == 0 and i > pos:
                return text[pos + 1:i], i + 1
        raise BibError(f"unclosed value starting on line {text.count(chr(10), 0, pos) + 1}")
    m = re.compile(r"[^,}\s]+").match(text, pos)
    if not m:
        raise BibError(f"missing value on line {text.count(chr(10), 0, pos) + 1}")
    return m[0], m.end()


def parse_bib(text: str) -> list[dict]:
    """Parse BibTeX entries. Text between entries is ignored, as BibTeX itself does."""
    entries = []
    header = re.compile(r"@(\w+)\s*\{\s*([^,\s{}]+)\s*,")
    field = re.compile(r"([A-Za-z][\w-]*)\s*=\s*")
    gap = re.compile(r"[\s,]*")
    pos = 0
    while m := header.search(text, pos):
        kind, key, pos = m[1].lower(), m[2], m.end()
        fields: dict[str, str] = {}
        while True:
            pos = gap.match(text, pos).end()
            if pos >= len(text):
                raise BibError(f"entry '{key}' is never closed")
            if text[pos] == "}":
                pos += 1
                break
            fm = field.match(text, pos)
            if not fm:
                line = text.count("\n", 0, pos) + 1
                raise BibError(f"entry '{key}': cannot read a field on line {line}")
            value, pos = _bib_value(text, fm.end())
            fields[fm[1].lower()] = value
        entries.append({"type": kind, "key": key, "fields": fields})
    return entries


def tex(value: str) -> str:
    """Reduce the light LaTeX found in BibTeX values to plain text."""
    out = re.sub(r"\s+", " ", value).strip()
    out = out.replace("---", "—").replace("--", "–")
    out = re.sub(r"\\([&%_#$])", r"\1", out)
    return out.replace("~", " ").replace("{", "").replace("}", "")


def author_names(raw: str) -> list[str]:
    names = []
    for name in re.split(r"\s+and\s+", tex(raw)):
        if "," in name:
            last, first = (part.strip() for part in name.split(",", 1))
            name = f"{first} {last}"
        names.append(name)
    return names


def bibtex_export(entry: dict) -> str:
    lines = []
    for name, raw in entry["fields"].items():
        value = re.sub(r"\s+", " ", raw).strip()
        if name in SITE_ONLY_FIELDS or not value:
            continue
        if name == "doi":
            value = re.sub(r"^https?://(dx\.)?doi\.org/", "", value)
        lines.append(f"  {name} = {{{value}}}")
    return f"@{entry['type']}{{{entry['key']},\n" + ",\n".join(lines) + "\n}"


class Publication:
    def __init__(self, entry: dict, site: dict, citations: dict):
        f = {k: v for k, v in entry["fields"].items() if v.strip()}
        self.key = entry["key"]
        self.slug = re.sub(r"[^A-Za-z0-9]+", "-", self.key).strip("-")
        self.type = entry["type"]
        self.title = tex(f.get("title", ""))
        if not self.title or "year" not in f:
            raise BibError(f"entry '{self.key}' needs both a title and a year")
        self.year = int(tex(f["year"]))
        self.authors = author_names(f.get("author", ""))
        self.equal = int(f.get("equal_contrib", "0"))
        self.abbr = tex(f.get("abbr", ""))
        self.topic = tex(f.get("topic", ""))
        self.highlight = tex(f.get("highlight", ""))
        self.abstract = tex(f.get("abstract", ""))
        self.keywords = tex(f.get("keywords", ""))
        self.selected = f.get("selected", "").strip().lower() == "true"
        self.bibtex = bibtex_export(entry)
        self.venue, self.venue_detail = self._venue(f)

        doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", f.get("doi", "").strip())
        arxiv = f.get("arxiv", "").strip()
        paper = f.get("url", "").strip() or (f"https://doi.org/{doi}" if doi else "")
        self.links = []  # (label, url)
        if paper:
            self.links.append(("Paper", paper))
        if arxiv:
            self.links.append(("arXiv", f"https://arxiv.org/abs/{arxiv}"))
        for name, label in (("website", "Project page"), ("code", "Code"), ("dataset", "Dataset")):
            if name in f:
                self.links.append((label, f[name].strip()))
        self.href = self.links[0][1] if self.links else ""

        scholar_id = f.get("google_scholar_id", "").strip()
        self.cited_by = citations.get("counts", {}).get(scholar_id)
        user = site["scholar_id"]
        self.scholar_url = (
            f"https://scholar.google.com/citations?view_op=view_citation&hl=en&user={user}"
            f"&citation_for_view={user}:{scholar_id}"
        ) if scholar_id else ""

    @staticmethod
    def _venue(f: dict) -> tuple[str, str]:
        pages = re.sub(r"(?<=\d)-(?=\d)", "–", tex(f.get("pages", "")))
        volume, number = tex(f.get("volume", "")), tex(f.get("number", ""))
        issue = f"{volume}({number})" if volume and number else (f"vol. {volume}" if volume else "")
        if "journal" in f:
            return tex(f["journal"]), ", ".join(x for x in (issue, pages) if x)
        if "booktitle" in f:
            if pages:
                pages = ("pp. " if "–" in pages else "p. ") + pages
            return tex(f["booktitle"]), ", ".join(x for x in (issue, pages) if x)
        if "school" in f:
            return tex(f["school"]), ""
        return tex(f.get("publisher", "")), ""

    @property
    def kind(self) -> str:
        if self.type == "mastersthesis":
            return "Master's thesis"
        if self.type == "phdthesis":
            return "Ph.D. thesis"
        return ""

    @property
    def search_text(self) -> str:
        parts = [self.title, " ".join(self.authors), self.venue, self.abbr, self.topic, self.keywords, str(self.year)]
        return " ".join(parts).lower()


def load_publications(site: dict, citations: dict) -> list[Publication]:
    entries = parse_bib((CONTENT / "papers.bib").read_text(encoding="utf-8"))
    pubs = [Publication(e, site, citations) for e in entries]
    slugs = [p.slug for p in pubs]
    if len(set(slugs)) != len(slugs):
        raise BibError("two entries in papers.bib share the same key")
    return sorted(pubs, key=lambda p: -p.year)  # stable: file order within a year


# ---------------------------------------------------------------------------
# Components
# ---------------------------------------------------------------------------

def render_pub(pub: Publication, me: str) -> str:
    authors = []
    for i, name in enumerate(pub.authors):
        mark = "<sup>*</sup>" if i < pub.equal else ""
        label = f"<strong>{esc(name)}</strong>" if name == me else esc(name)
        authors.append(label + mark)
    author_line = ", ".join(authors)
    if pub.equal:
        author_line += ' <span class="pub-footnote"><sup>*</sup>equal contribution</span>'

    venue = [f'<span class="pub-venue-name">{esc(pub.venue)}</span>'] if pub.venue else []
    if pub.kind:
        venue.insert(0, esc(pub.kind))
    venue += [esc(x) for x in (pub.venue_detail, str(pub.year)) if x]
    venue_line = ", ".join(venue)
    if pub.highlight:
        venue_line += f' <span class="pub-highlight">{esc(pub.highlight)}</span>'

    tags = ""
    if pub.abbr:
        tags += f'<span class="badge">{esc(pub.abbr)}</span>'
    if pub.topic:
        tags += f'<span class="pub-topic">{esc(pub.topic)}</span>'

    title = link(pub.href, pub.title) if pub.href else esc(pub.title)

    actions, panels = [], []
    if pub.abstract:
        actions.append(f'<button type="button" class="chip" data-toggle="abs-{pub.slug}" aria-expanded="false" aria-controls="abs-{pub.slug}">Abstract</button>')
        panels.append(f'<div class="pub-panel" id="abs-{pub.slug}" hidden><p>{esc(pub.abstract)}</p></div>')
    actions.append(f'<button type="button" class="chip" data-toggle="bib-{pub.slug}" aria-expanded="false" aria-controls="bib-{pub.slug}">BibTeX</button>')
    panels.append(
        f'<div class="pub-panel pub-bibtex" id="bib-{pub.slug}" hidden>'
        f'<button type="button" class="copy" data-copy="bib-{pub.slug}">Copy</button>'
        f"<pre><code>{esc(pub.bibtex)}</code></pre></div>"
    )
    actions += [link(url, label, "chip") for label, url in pub.links]
    if pub.cited_by:
        actions.append(link(pub.scholar_url, f"Cited by {pub.cited_by}", "chip chip-quiet"))

    return f"""<li class="pub" data-topic="{esc(pub.topic)}" data-search="{esc(pub.search_text)}">
  <div class="pub-tags">{tags}</div>
  <h3 class="pub-title">{title}</h3>
  <p class="pub-authors">{author_line}</p>
  <p class="pub-venue">{venue_line}</p>
  <div class="pub-actions">{''.join(actions)}</div>
  {''.join(panels)}
</li>"""


def render_project_card(project: dict) -> str:
    extra = "".join(link(l["url"], l["label"], "card-link") for l in project.get("links", []))
    return f"""<article class="card">
  <span class="badge">{esc(project['tag'])}</span>
  <h3 class="card-name"><a href="{esc(project['url'])}"{' target="_blank" rel="noopener"' if is_external(project['url']) else ''}>{esc(project['name'])}</a></h3>
  <p class="card-title">{inline(project['title'])}</p>
  <p class="card-summary">{inline(project['summary'])}</p>
  <p class="card-links"><span class="card-go">{esc(project.get('url_label', 'Open'))} <span aria-hidden="true">→</span></span>{extra}</p>
</article>"""


def section(title: str, body: str, note: str = "", cls: str = "") -> str:
    """A band with its heading in the left rail and its content beside it."""
    note_html = f'<p class="rail-note">{note}</p>' if note else ""
    return f"""<section class="band {cls}">
  <div class="wrap rail-grid">
    <div class="rail"><h2>{esc(title)}</h2>{note_html}</div>
    <div class="rail-body">{body}</div>
  </div>
</section>"""


def page_head(title: str, lead: str = "") -> str:
    lead_html = f'<p class="page-lead">{lead}</p>' if lead else ""
    return f'<header class="page-head"><div class="wrap"><h1>{esc(title)}</h1>{lead_html}</div></header>'


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------

class Site:
    def __init__(self):
        with open(CONTENT / "site.toml", "rb") as fh:
            self.data = tomllib.load(fh)
        self.meta = self.data["site"]
        self.citations = json.loads((CONTENT / "citations.json").read_text(encoding="utf-8"))
        self.pubs = load_publications(self.meta, self.citations)
        self.pages: list[str] = []  # paths written, for the sitemap
        self.today = date.today()

    def asset(self, path: str) -> str:
        """Root-relative URL of a static file, with a content hash so browsers pick up changes."""
        digest = hashlib.sha1((STATIC / path.lstrip("/")).read_bytes()).hexdigest()[:8]
        return f"{path}?v={digest}"

    def write(self, path: str, title: str, body: str, description: str = "", listed: bool = True) -> None:
        meta = self.meta
        name = meta["name"]
        full_title = name if path == "/" else f"{title} | {name}"
        description = description or meta["description"]
        canonical = meta["url"].rstrip("/") + path
        nav = []
        for label, href in NAV:
            current = path == href or (href != "/" and path.startswith(href))
            state = ' aria-current="page"' if current else ""
            nav.append(f'<a href="{href}"{state}>{label}</a>')
        nav.append(f'<a href="{esc(meta["cv"])}">CV</a>')

        page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(description)}">
<meta name="author" content="{esc(name)}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{esc(name)}">
<meta property="og:title" content="{esc(full_title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:image" content="{esc(meta['url'].rstrip('/') + meta['photo'])}">
<meta name="twitter:card" content="summary">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="preload" href="/assets/fonts/inter-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/assets/fonts/newsreader-latin.woff2" as="font" type="font/woff2" crossorigin>
<script>(function(){{try{{var t=localStorage.getItem("theme")||(matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light");document.documentElement.dataset.theme=t}}catch(e){{}}}})()</script>
<link rel="stylesheet" href="{self.asset('/style.css')}">
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="site-header">
  <div class="wrap site-header-inner">
    <a class="brand" href="/">{esc(name)}</a>
    <nav class="site-nav" aria-label="Main">{''.join(nav)}</nav>
    <button type="button" class="theme-toggle" aria-label="Switch between light and dark theme">
      <svg class="icon-moon" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>
      <svg class="icon-sun" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="5"/><path d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"/></svg>
    </button>
  </div>
</header>
<main id="main">
{body}
</main>
<footer class="site-footer">
  <div class="wrap site-footer-inner">
    <span>© {self.today.year} {esc(name)}</span>
    <span>Last updated {self.today:%B %Y}</span>
  </div>
</footer>
<script src="{self.asset('/site.js')}" defer></script>
</body>
</html>
"""
        target = DIST / path.lstrip("/")
        if path.endswith("/"):
            target = target / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(page, encoding="utf-8", newline="\n")
        if listed:
            self.pages.append(path)

    # -- pages --------------------------------------------------------------

    def home(self) -> None:
        meta, data = self.meta, self.data
        buttons = "".join(
            link(l["url"], l["label"], "btn btn-primary" if l.get("primary") else "btn") for l in data["links"]
        )
        hero = f"""<section class="hero">
  <div class="wrap hero-grid">
    <div class="hero-text">
      <p class="eyebrow">{esc(meta['role'])} · {link(meta['affiliation_url'], meta['affiliation'])}</p>
      <h1>{esc(meta['name'])}</h1>
      <p class="lead">{inline(data['about']['lead'])}</p>
      <div class="hero-bio">{paragraphs(data['about']['bio'])}</div>
      <p class="btn-row">{buttons}</p>
    </div>
    <img class="portrait" src="{esc(meta['photo'])}" alt="Portrait of {esc(meta['name'])}" width="295" height="413">
  </div>
</section>"""

        featured = [p for p in data.get("projects", []) if p.get("featured", True)]
        selected = [p for p in self.pubs if p.selected]
        awards = "".join(
            f'<li class="entry"><span class="entry-label">{esc(a["year"])}</span>'
            f'<div><p class="entry-title">{inline(a["title"])}</p>'
            + (f'<p class="entry-meta">{inline(a["detail"])}</p>' if a.get("detail") else "")
            + "</div></li>"
            for a in data.get("awards", [])
        )
        body = hero
        if featured:
            body += section(
                "Projects",
                f'<div class="cards">{"".join(render_project_card(p) for p in featured)}</div>',
                note='<a href="/projects/">All projects →</a>',
            )
        if selected:
            body += section(
                "Selected publications",
                f'<ol class="pubs">{"".join(render_pub(p, meta["name"]) for p in selected)}</ol>',
                note=f'<a href="/publications/">All {len(self.pubs)} publications →</a>',
            )
        if awards:
            body += section("Awards", f'<ul class="entries">{awards}</ul>')

        person = {
            "@context": "https://schema.org",
            "@type": "Person",
            "name": meta["name"],
            "url": meta["url"],
            "image": meta["url"].rstrip("/") + meta["photo"],
            "jobTitle": meta["role"],
            "affiliation": {"@type": "CollegeOrUniversity", "name": meta["affiliation"], "url": meta["affiliation_url"]},
            "sameAs": [l["url"] for l in data["links"] if is_external(l["url"])],
        }
        body += f'<script type="application/ld+json">{json.dumps(person)}</script>'
        self.write("/", meta["name"], body)

    def publications(self) -> None:
        meta = self.meta
        topics = list(dict.fromkeys(p.topic for p in self.pubs if p.topic))
        chips = '<button type="button" class="chip" data-topic="" aria-pressed="true">All</button>' + "".join(
            f'<button type="button" class="chip" data-topic="{esc(t)}" aria-pressed="false">{esc(t)}</button>' for t in topics
        )
        filters = f"""<div class="wrap pub-filter" hidden>
  <input type="search" id="pub-search" placeholder="Search title, author, venue…" aria-label="Search publications">
  <div class="pub-topics" role="group" aria-label="Filter by topic">{chips}</div>
</div>"""

        groups = []
        for year in dict.fromkeys(p.year for p in self.pubs):
            items = "".join(render_pub(p, meta["name"]) for p in self.pubs if p.year == year)
            groups.append(f"""<section class="band year-group">
  <div class="wrap rail-grid">
    <div class="rail"><h2>{year}</h2></div>
    <div class="rail-body"><ol class="pubs">{items}</ol></div>
  </div>
</section>""")

        profile = self.citations.get("profile")
        scholar = f"https://scholar.google.com/citations?user={meta['scholar_id']}&hl=en"
        lead = f"{len(self.pubs)} publications."
        if profile:
            lead += (
                f' {link(scholar, "Google Scholar")}: {profile["citations"]} citations, h-index {profile["h_index"]},'
                f' i10-index {profile["i10_index"]} (as of {month_year(self.citations["updated"])}).'
            )
        body = (
            page_head("Publications", lead)
            + filters
            + "".join(groups)
            + '<p class="wrap pub-empty" hidden>No publications match.</p>'
        )
        self.write("/publications/", "Publications", body, f"Publications by {meta['name']}.")

    def projects(self) -> None:
        data = self.data
        body = page_head("Projects", "Research projects with their own pages, followed by earlier research and engineering work.")
        cards = "".join(render_project_card(p) for p in data.get("projects", []))
        if cards:
            body += section("Project pages", f'<div class="cards">{cards}</div>')
        others = ""
        for p in data.get("other_projects", []):
            points = "".join(f"<li>{inline(x)}</li>" for x in p.get("points", []))
            others += (
                f'<li class="entry"><span class="entry-label">{esc(p["period"])}</span>'
                f'<div><p class="entry-title">{inline(p["title"])}</p><ul class="points">{points}</ul></div></li>'
            )
        if others:
            body += section("Other projects", f'<ul class="entries">{others}</ul>')
        self.write("/projects/", "Projects", body, f"Research and engineering projects by {self.meta['name']}.")

    def teaching(self) -> None:
        body = page_head("Teaching")
        for block in self.data.get("teaching", []):
            rows = "".join(
                f'<li class="entry"><span class="entry-label">{esc(c["code"])}</span>'
                f'<div><p class="entry-title">{inline(c["title"])}</p>'
                f'<p class="entry-meta">{esc(block["role"])} · {esc(c["terms"])}</p></div></li>'
                for c in block["courses"]
            )
            body += section(block["institution"], f'<ul class="entries">{rows}</ul>')
        self.write("/teaching/", "Teaching", body, f"Courses taught by {self.meta['name']}.")

    def service(self) -> None:
        body = page_head("Services")
        for block in self.data.get("service", []):
            rows = "".join(
                f'<li class="entry"><span class="entry-label">{inline(g["name"])}</span>'
                f'<ul class="plain">{"".join(f"<li>{inline(x)}</li>" for x in g["items"])}</ul></li>'
                for g in block["groups"]
            )
            body += section(block["heading"], f'<ul class="entries">{rows}</ul>')
        self.write("/review/", "Services", body, f"Academic service by {self.meta['name']}.")

    def custom_pages(self) -> None:
        for page in self.data.get("pages", []):
            fragment = (CONTENT / page["source"]).read_text(encoding="utf-8")
            self.write(page["path"], page["title"], fragment, page.get("description", ""))

    def extras(self) -> None:
        cv = esc(self.meta["cv"])
        (DIST / "cv").mkdir(exist_ok=True)
        (DIST / "cv" / "index.html").write_text(
            f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>CV | {esc(self.meta["name"])}</title>'
            f'<meta http-equiv="refresh" content="0; url={cv}"><link rel="canonical" href="{cv}"></head>'
            f'<body><p><a href="{cv}">Open the CV (PDF)</a></p></body></html>\n',
            encoding="utf-8",
        )
        self.write(
            "/404.html",
            "Page not found",
            page_head("Page not found", 'Nothing lives at this address. <a href="/">Go to the home page</a>.'),
            listed=False,
        )
        base = self.meta["url"].rstrip("/")
        urls = "".join(f"  <url><loc>{esc(base + p)}</loc></url>\n" for p in self.pages)
        (DIST / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n',
            encoding="utf-8",
        )
        (DIST / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n", encoding="utf-8")
        (DIST / ".nojekyll").write_text("", encoding="utf-8")  # GitHub Pages: serve the files as they are


def build() -> None:
    if DIST.exists():
        shutil.rmtree(DIST)
    shutil.copytree(STATIC, DIST)
    site = Site()
    site.home()
    site.publications()
    site.projects()
    site.teaching()
    site.service()
    site.custom_pages()
    site.extras()
    selected = sum(p.selected for p in site.pubs)
    print(f"Built {len(site.pages)} pages, {len(site.pubs)} publications ({selected} selected) -> {DIST}")


def serve(port: int = 8000) -> None:
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    handler = partial(SimpleHTTPRequestHandler, directory=str(DIST))
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
        print(f"Serving http://localhost:{port}  (Ctrl+C to stop)")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    try:
        build()
    except (BibError, KeyError, tomllib.TOMLDecodeError, FileNotFoundError) as err:
        sys.exit(f"Build failed: {type(err).__name__}: {err}")
    if "--serve" in sys.argv:
        serve()
