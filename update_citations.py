#!/usr/bin/env python3
"""Refresh per-paper citation counts in content/citations.json from Google Scholar.

    python update_citations.py             refresh every paper that has a google_scholar_id
    python update_citations.py --missing   only fetch papers that have no count yet

Standard library only. Google Scholar often blocks scripted requests; a paper whose
page cannot be read keeps its previous count. The "profile" numbers (total citations,
h-index, i10-index) are not fetched: edit them by hand in citations.json.
"""

from __future__ import annotations

import json
import random
import re
import sys
import time
import tomllib
import urllib.request
from datetime import date

from build import CONTENT, parse_bib

CACHE = CONTENT / "citations.json"
USER_AGENT = "Mozilla/5.0 (compatible; CitationBot/1.0)"


def cited_by(page: str) -> int | None:
    """Citation count from an article page, or None if the page does not show one."""
    for pattern in (
        r'<meta[^>]+name="description"[^>]+content="[^"]*?Cited by (\d[\d,]*)',
        r'<meta[^>]+property="og:description"[^>]+content="[^"]*?Cited by (\d[\d,]*)',
        r">\s*Cited by (\d[\d,]*)\s*<",
    ):
        if m := re.search(pattern, page):
            return int(m[1].replace(",", ""))
    return None


def main() -> None:
    only_missing = "--missing" in sys.argv
    with open(CONTENT / "site.toml", "rb") as fh:
        user = tomllib.load(fh)["site"]["scholar_id"]
    entries = parse_bib((CONTENT / "papers.bib").read_text(encoding="utf-8"))
    ids = list(dict.fromkeys(
        e["fields"]["google_scholar_id"].strip() for e in entries if e["fields"].get("google_scholar_id", "").strip()
    ))
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    counts = cache.setdefault("counts", {})

    updated = failed = 0
    for i, article in enumerate(ids, 1):
        if only_missing and article in counts:
            print(f"[{i}/{len(ids)}] {article}: kept {counts[article]}")
            continue
        url = (
            f"https://scholar.google.com/citations?view_op=view_citation&hl=en&user={user}"
            f"&citation_for_view={user}:{article}"
        )
        time.sleep(random.uniform(2.0, 4.0))  # stay well below Scholar's rate limit
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=30) as response:
                count = cited_by(response.read().decode("utf-8", errors="replace"))
        except OSError as err:
            count = None
            print(f"[{i}/{len(ids)}] {article}: request failed ({err})")
        if count is None:
            failed += 1
            print(f"[{i}/{len(ids)}] {article}: no count found, kept {counts.get(article, 'none')}")
        else:
            counts[article] = count
            updated += 1
            print(f"[{i}/{len(ids)}] {article}: {count}")

    if updated:
        cache["counts"] = dict(sorted(counts.items()))
        cache["updated"] = date.today().isoformat()
        CACHE.write_text(json.dumps(cache, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"\nUpdated {updated}, failed {failed}. " + ("Saved citations.json." if updated else "citations.json left unchanged."))


if __name__ == "__main__":
    main()
