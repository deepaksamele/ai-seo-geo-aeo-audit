#!/usr/bin/env python3
"""Content gap between your site and competitors, from audit out_dirs.

Run the audit (--quick is enough) on your site and on 1-3 competitors, then:

    python content_gap.py OUR_OUT_DIR COMP_OUT_DIR [COMP_OUT_DIR ...] [--min-words 300] [-o gap.md]

For every competitor content page it finds your closest page by topic words (title + H1 + H2s).
A competitor page with no close match is a topic gap. It also lists question headings
competitors answer that you do not (AEO/FAQ ideas). Output: Markdown + gap.json.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlparse

STOP = set("""a an the and or of to in on for with by from at as is are be was were it this that these those your you our we
how what why when where which who best top guide vs versus complete ultimate 2024 2025 2026 2027 new free online
ka ki ke hai kya kaise aur se me""".split())
WORD = re.compile(r"[a-z0-9\u0900-\u097f]+")
SKIP_PATH = re.compile(r"/(tags?|category|author|page/\d+|cart|checkout|account|login|privacy|terms|cookie)", re.I)


def load(out_dir: Path) -> list[dict]:
    rows = []
    for line in (out_dir / "pages.jsonl").open(encoding="utf-8"):
        if not line.strip():
            continue
        p = json.loads(line)
        if p.get("status") != 200 or "text/html" not in (p.get("content_type") or ""):
            continue
        if SKIP_PATH.search(urlparse(p.get("final_url") or p["url"]).path):
            continue
        rows.append(p)
    return rows


def topic_words(p: dict) -> set[str]:
    text = " ".join([p.get("title", "")] + (p.get("h1") or [])[:2] + (p.get("h2") or [])[:15]).lower()
    return {w for w in WORD.findall(text) if w not in STOP and len(w) > 2}


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def norm_q(q: str) -> str:
    return " ".join(w for w in WORD.findall(q.lower()) if w not in STOP)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ours", type=Path)
    ap.add_argument("competitors", type=Path, nargs="+")
    ap.add_argument("--min-words", type=int, default=300, help="ignore thin competitor pages")
    ap.add_argument("--threshold", type=float, default=0.25, help="topic overlap below this = gap")
    ap.add_argument("-o", "--output", type=Path)
    a = ap.parse_args()

    ours = load(a.ours)
    our_topics = [(p, topic_words(p)) for p in ours]
    our_q = {norm_q(q) for p in ours for q in (p.get("question_headings") or [])}
    gaps, weaker, questions = [], [], []
    for comp_dir in a.competitors:
        for p in load(comp_dir):
            if p.get("word_count", 0) < a.min_words:
                continue
            words = topic_words(p)
            if len(words) < 2:
                continue
            best_page, best = None, 0.0
            for op, ow in our_topics:
                s = jaccard(words, ow)
                if s > best:
                    best_page, best = op, s
            row = {
                "competitor": urlparse(p["url"]).netloc,
                "url": p.get("final_url") or p["url"],
                "title": (p.get("title") or "")[:90],
                "words": p.get("word_count", 0),
                "questions": len(p.get("question_headings") or []),
                "faq": bool(p.get("has_faq_section")),
                "our_best_match": (best_page or {}).get("url"),
                "our_words": (best_page or {}).get("word_count", 0),
                "overlap": round(best, 2),
            }
            if best < a.threshold:
                gaps.append(row)
            elif row["our_words"] and row["words"] > 1.5 * row["our_words"]:
                weaker.append(row)
            for q in p.get("question_headings") or []:
                nq = norm_q(q)
                if nq and nq not in our_q:
                    questions.append({"competitor": row["competitor"], "question": q.strip()[:140], "url": row["url"]})

    gaps.sort(key=lambda r: (r["questions"], r["words"]), reverse=True)
    weaker.sort(key=lambda r: r["words"] - r["our_words"], reverse=True)
    seen, uniq_q = set(), []
    for q in questions:
        k = norm_q(q["question"])
        if k not in seen:
            seen.add(k)
            uniq_q.append(q)

    md = ["# Content gap report", "", f"Our pages: {len(ours)} | Competitor dirs: {len(a.competitors)}", "",
          f"## 1. Topics competitors cover and we do not ({len(gaps)})", "",
          "| Competitor | Page | Words | Questions | FAQ |", "|---|---|---|---|---|"]
    md += [f"| {r['competitor']} | [{r['title'] or r['url']}]({r['url']}) | {r['words']} | {r['questions']} | {'yes' if r['faq'] else 'no'} |" for r in gaps[:40]]
    md += ["", f"## 2. Same topic, competitor page much deeper ({len(weaker)})", "",
           "| Competitor page | Words | Our page | Our words |", "|---|---|---|---|"]
    md += [f"| [{r['title']}]({r['url']}) | {r['words']} | {r['our_best_match']} | {r['our_words']} |" for r in weaker[:25]]
    md += ["", f"## 3. Questions competitors answer and we do not ({len(uniq_q)})", ""]
    md += [f"- {q['question']} ({q['competitor']})" for q in uniq_q[:60]]
    text = "\n".join(md) + "\n"

    target = a.output or a.ours / "content_gap.md"
    target.write_text(text, encoding="utf-8")
    target.with_suffix(".json").write_text(json.dumps({"gaps": gaps, "weaker": weaker, "questions": uniq_q}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"ok": True, "file": str(target), "gaps": len(gaps), "weaker": len(weaker), "questions": len(uniq_q)}))


if __name__ == "__main__":
    main()
