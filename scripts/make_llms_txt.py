#!/usr/bin/env python3
"""Build an llms.txt file (llmstxt.org spec) from an audit out_dir.

Reads <out_dir>/pages.jsonl written by run_audit.py, keeps indexable 200 HTML pages that
canonicalise to themselves, groups them by page type and writes Markdown:

    # Site name
    > one-line summary
    ## Services / ## Products / ## Guides / ## About and contact
    - [Title](url): meta description
    ## Optional
    - lower-priority pages

Usage:
    python make_llms_txt.py OUT_DIR [--name "Brand"] [--summary "What the site is"]
                            [--max-per-section 25] [-o llms.txt]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from aiseo.business import page_type  # noqa: E402

SECTIONS = [
    ("Services", {"service", "location", "pricing", "landing"}),
    ("Products", {"product", "category"}),
    ("Guides and articles", {"article", "faq"}),
    ("About and contact", {"about", "contact", "author"}),
]
SKIP_TYPES = {"cart", "search", "tag", "pagination", "legal", "blog-index"}
ARTICLE_TYPES = {"Article", "BlogPosting", "NewsArticle"}


def _schema_types(page: dict) -> set[str]:
    types: set[str] = set()
    for block in page.get("json_ld") or []:
        items = block if isinstance(block, list) else [block]
        for item in items:
            if not isinstance(item, dict):
                continue
            for node in item.get("@graph", [item]) if isinstance(item.get("@graph"), list) else [item]:
                t = node.get("@type") if isinstance(node, dict) else None
                if isinstance(t, str):
                    types.add(t)
                elif isinstance(t, list):
                    types.update(x for x in t if isinstance(x, str))
    return types


def _kind(page: dict) -> str:
    kind = page_type(page.get("final_url") or page["url"])
    if kind == "other":
        st = _schema_types(page)
        if "Product" in st:
            return "product"
        if st & ARTICLE_TYPES or (page.get("word_count", 0) > 800 and page.get("date_signals")):
            return "article"
    return kind


def _indexable(page: dict) -> bool:
    if page.get("status") != 200 or "text/html" not in (page.get("content_type") or ""):
        return False
    robots = (page.get("meta_robots", "") + " " + page.get("x_robots_tag", "")).lower()
    if "noindex" in robots:
        return False
    canon = (page.get("canonical") or "").rstrip("/")
    own = (page.get("final_url") or page["url"]).rstrip("/")
    return not canon or canon == own


def _clean(text: str, limit: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "..."


def build(out_dir: Path, name: str | None, summary: str | None, per_section: int) -> str:
    pages = [json.loads(line) for line in (out_dir / "pages.jsonl").open(encoding="utf-8") if line.strip()]
    pages = [p for p in pages if _indexable(p)]
    if not pages:
        raise SystemExit("No indexable 200 HTML pages in pages.jsonl")
    pages.sort(key=lambda p: (p.get("depth", 9), -p.get("word_count", 0)))
    home = next((p for p in pages if urlparse(p.get("final_url") or p["url"]).path in ("", "/")), pages[0])
    site_name = name or (home.get("og") or {}).get("og:site_name") or _clean(home.get("title", ""), 60) or urlparse(home["url"]).netloc
    site_summary = summary or _clean(home.get("meta_description") or home.get("first_paragraph", ""), 220)

    buckets: dict[str, list[dict]] = {s: [] for s, _ in SECTIONS}
    optional: list[dict] = []
    for p in pages:
        if p is home:
            continue
        kind = _kind(p)
        if kind in SKIP_TYPES:
            continue
        for section, kinds in SECTIONS:
            if kind in kinds:
                buckets[section].append(p)
                break
        else:
            optional.append(p)

    def line(p: dict) -> str:
        title = _clean(p.get("title") or (p.get("h1") or [""])[0] or p["url"], 80).replace("[", "(").replace("]", ")")
        desc = _clean(p.get("meta_description") or p.get("first_paragraph", ""), 160)
        url = p.get("final_url") or p["url"]
        return f"- [{title}]({url})" + (f": {desc}" if desc else "")

    out = [f"# {site_name}", ""]
    if site_summary:
        out += [f"> {site_summary}", ""]
    for section, _ in SECTIONS:
        rows = buckets[section][:per_section]
        if rows:
            out += [f"## {section}", ""] + [line(p) for p in rows] + [""]
    leftovers = optional + [p for s, _ in SECTIONS for p in buckets[s][per_section:]]
    if leftovers:
        out += ["## Optional", ""] + [line(p) for p in leftovers[:per_section]] + [""]
    return "\n".join(out).rstrip() + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--name")
    ap.add_argument("--summary")
    ap.add_argument("--max-per-section", type=int, default=25)
    ap.add_argument("-o", "--output", type=Path)
    a = ap.parse_args()
    text = build(a.out_dir, a.name, a.summary, a.max_per_section)
    target = a.output or a.out_dir / "llms.txt"
    target.write_text(text, encoding="utf-8")
    print(json.dumps({"ok": True, "file": str(target), "links": text.count("\n- [")}))


if __name__ == "__main__":
    main()
