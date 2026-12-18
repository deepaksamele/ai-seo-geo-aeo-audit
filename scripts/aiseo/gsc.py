"""Google Search Console import: joins a Performance export with the crawl.

Input (--gsc): the ZIP that Search Console's Performance report "Export > Download CSV" produces, the
folder it unzips to, or a single Pages.csv / Queries.csv. Columns are read by position
(key, clicks, impressions, CTR, position), so any interface language works.

Findings:
  gsc-traffic-pages-at-risk   pages that earn search clicks but are noindex, error, redirect or canonicalised away
  gsc-pages-not-crawled       pages Google shows in search that the crawl could not reach through links
  gsc-low-ctr                 page-one pages whose click-through rate is far below the expected rate for their position
  gsc-striking-distance       pages ranking 8 to 20 with real impressions (fastest wins)
  gsc-question-queries        question searches the site already appears for (FAQ / answer-block material)
  gsc-zero-impressions        indexable pages with no impressions (only when the export is complete)
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path
from urllib.parse import urlparse

from .crawl import normalize
from .findings import Collector

# Typical organic CTR by position (rounded industry averages, desktop + mobile).
EXPECTED_CTR = {1: 0.28, 2: 0.15, 3: 0.11, 4: 0.08, 5: 0.06, 6: 0.05, 7: 0.04, 8: 0.03, 9: 0.025, 10: 0.02}
QUESTION_RE = re.compile(r"^(how|what|why|when|where|which|who|whom|whose|can|does|do|is|are|should|will|kya|kaise|kyu|kyon|kab|kahan|kaun)\b|\?$", re.I)
EXPORT_ROW_LIMIT = 1000


def _num(s: str) -> float:
    s = (s or "").strip().replace("%", "").replace("\u00a0", "")
    if "," in s and "." not in s:
        s = s.replace(",", ".") if re.search(r",\d{1,2}$", s) else s.replace(",", "")
    s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return 0.0


def _rows(text: str) -> list[dict]:
    rd = csv.reader(io.StringIO(text.lstrip("\ufeff")))
    header = next(rd, None)
    out = []
    for row in rd:
        if len(row) < 5 or not row[0].strip():
            continue
        ctr = _num(row[3])
        out.append({"key": row[0].strip(), "clicks": int(_num(row[1])), "impressions": int(_num(row[2])), "ctr": ctr / 100 if ctr > 1 or "%" in row[3] else ctr, "position": _num(row[4])})
    return out if header else []


def load_export(path: str) -> dict:
    """Returns {"pages": [...], "queries": [...], "source": str}."""
    p = Path(path)
    files: dict[str, str] = {}
    if p.is_file() and p.suffix.lower() == ".zip":
        with zipfile.ZipFile(p) as z:
            for name in z.namelist():
                if name.lower().endswith(".csv"):
                    files[Path(name).name] = z.read(name).decode("utf-8-sig", errors="replace")
    elif p.is_dir():
        for f in p.glob("*.csv"):
            files[f.name] = f.read_text(encoding="utf-8-sig", errors="replace")
    elif p.is_file():
        files[p.name] = p.read_text(encoding="utf-8-sig", errors="replace")
    pages, queries = [], []
    for name, text in files.items():
        rows = _rows(text)
        if not rows:
            continue
        if rows[0]["key"].startswith(("http://", "https://")):
            pages = rows
        elif name.lower().startswith(("quer", "consult", "abfrag", "requ")) or not queries:
            if not re.match(r"^\d{4}-\d{2}-\d{2}$", rows[0]["key"]) and len(rows[0]["key"]) < 200 and not re.match(r"^[A-Z]{3}$|^(DESKTOP|MOBILE|TABLET)$", rows[0]["key"]):
                queries = rows
    return {"pages": pages, "queries": queries, "source": str(p)}


def analyze_gsc(path: str, pages: list, home_url: str) -> dict:
    """Returns {"technical": Collector, "content": Collector, "summary": dict}."""
    tech = Collector("technical")
    cont = Collector("content")
    data = load_export(path)
    gp, gq = data["pages"], data["queries"]
    summary = {"source": data["source"], "pages_rows": len(gp), "query_rows": len(gq), "clicks": sum(r["clicks"] for r in gp), "impressions": sum(r["impressions"] for r in gp)}
    if not gp and not gq:
        tech.skipped("gsc-import", "Search Console data", f"no Pages or Queries rows found in {path}")
        return {"technical": tech, "content": cont, "summary": summary}
    grp = "Search Console"
    host = urlparse(home_url).netloc.replace("www.", "")
    crawled = {}
    for p in pages:
        crawled.setdefault(normalize(p.url), p)
        if p.final_url:
            crawled.setdefault(normalize(p.final_url), p)
    site_rows = [r for r in gp if urlparse(r["key"]).netloc.replace("www.", "") == host and "#" not in r["key"]]

    # traffic pages that are broken or excluded
    at_risk = []
    for r in site_rows:
        p = crawled.get(normalize(r["key"]))
        if p is None or r["clicks"] < 1:
            continue
        robots = ((p.meta_robots or "") + " " + (p.x_robots_tag or "")).lower()
        if p.status >= 400 or p.status == 0:
            at_risk.append((r, f"returns HTTP {p.status}"))
        elif "noindex" in robots:
            at_risk.append((r, "is noindex"))
        elif p.redirect_chain and normalize(p.final_url) != normalize(r["key"]):
            at_risk.append((r, f"redirects to {p.final_url}"))
        elif p.canonical and normalize(p.canonical) != normalize(p.final_url or p.url):
            at_risk.append((r, f"canonicalises to {p.canonical}"))
    if at_risk:
        clicks = sum(r["clicks"] for r, _ in at_risk)
        tech.add("gsc-traffic-pages-at-risk", "critical" if clicks >= 100 else "high", f"{len(at_risk)} pages that earn search clicks are now excluded or broken ({clicks:,} clicks in the export period)", "These URLs still bring visitors from Google, but the live site now tells Google to drop or move them. Their traffic will fall away unless the signal is intentional and the replacement page is ready.", "For each URL decide: keep it (remove noindex, fix the error, point the canonical at itself) or move it properly (301 to the closest equivalent page and update internal links).", evidence=[f"{r['key']} {why} ({r['clicks']:,} clicks, {r['impressions']:,} impressions)" for r, why in sorted(at_risk, key=lambda x: -x[0]["clicks"])[:8]], affected_count=len(at_risk), pages=[r["key"] for r, _ in at_risk[:200]], effort="low", group=grp)
    elif site_rows:
        tech.passed("gsc-traffic-pages-at-risk", "Every page with search clicks is live, indexable and self-canonical")

    missing = [r for r in site_rows if normalize(r["key"]) not in crawled and r["impressions"] >= 10]
    if missing:
        tech.add("gsc-pages-not-crawled", "medium", f"{len(missing)} pages appear in Google but were not reached by following the site's links", "Google still knows these URLs (from old links, sitemaps or history), but the site does not link to them. Orphaned pages lose internal authority and drift down over time; some may be old URLs that should redirect.", "Link live pages from relevant hubs or the navigation; 301-redirect retired ones to the best current page.", evidence=[f"{r['key']} ({r['impressions']:,} impressions, pos {r['position']:.1f})" for r in sorted(missing, key=lambda x: -x["impressions"])[:8]], affected_count=len(missing), pages=[r["key"] for r in missing[:200]], effort="medium", group=grp)

    # CTR far below expectation on page one
    low_ctr = []
    for r in site_rows + gq:
        pos = round(r["position"])
        if 1 <= pos <= 10 and r["impressions"] >= 200:
            exp = EXPECTED_CTR[pos]
            if r["ctr"] < exp * 0.5:
                low_ctr.append((r, exp))
    if low_ctr:
        lost = sum(int(r["impressions"] * exp - r["clicks"]) for r, exp in low_ctr)
        cont.add("gsc-low-ctr", "medium", f"{len(low_ctr)} page-one results get far fewer clicks than their position should earn (about {max(lost, 0):,} clicks left on the table)", "The page already ranks on page one, so Google trusts it; searchers are simply choosing other results. That is almost always the title and description not matching what the searcher wants.", "Rewrite the title and meta description of each listed page around the main query: lead with the answer or benefit, include the query wording, add a number, price or year where true, and keep titles under 60 characters.", evidence=[f"{r['key']}: pos {r['position']:.1f}, CTR {r['ctr'] * 100:.1f}% vs ~{exp * 100:.0f}% expected, {r['impressions']:,} impressions" for r, exp in sorted(low_ctr, key=lambda x: -(x[0]["impressions"] * x[1] - x[0]["clicks"]))[:8]], affected_count=len(low_ctr), effort="low", group=grp)

    striking = [r for r in site_rows + gq if 8 <= r["position"] <= 20 and r["impressions"] >= 100]
    if striking:
        cont.add("gsc-striking-distance", "low", f"{len(striking)} pages and queries rank in positions 8 to 20 (striking distance)", "Moving from page two to the top five multiplies clicks several times over, and these are the cheapest wins because Google already sees the page as relevant.", "For each item: expand the section that answers the query, add the query to an H2 and the first paragraph, add internal links from strong pages using a descriptive anchor, and refresh the date-sensitive facts.", evidence=[f"{r['key']}: pos {r['position']:.1f}, {r['impressions']:,} impressions, {r['clicks']:,} clicks" for r in sorted(striking, key=lambda x: -x["impressions"])[:10]], affected_count=len(striking), effort="medium", group=grp)

    questions = [r for r in gq if QUESTION_RE.search(r["key"]) and r["impressions"] >= 20]
    if questions:
        cont.add("gsc-question-queries", "info", f"The site already shows up for {len(questions)} question searches", "Question queries are what AI Overviews, ChatGPT and Perplexity answer directly. A short, direct answer block on the matching page makes it the passage they quote.", "Add a 40 to 60 word answer under an H2 phrased as the question on the best matching page, and group related questions into an FAQ section with FAQPage schema where it fits.", evidence=[f"{r['key']} ({r['impressions']:,} impressions, pos {r['position']:.1f})" for r in sorted(questions, key=lambda x: -x["impressions"])[:10]], affected_count=len(questions), effort="low", group=grp)

    if gp and len(gp) < EXPORT_ROW_LIMIT:
        seen = {normalize(r["key"]) for r in gp}
        idx = [p for p in pages if p.status == 200 and "text/html" in (p.content_type or "") and "noindex" not in (p.meta_robots or "").lower() and (not p.canonical or normalize(p.canonical) == normalize(p.final_url or p.url)) and p.depth < 99]
        zero = [p for p in idx if normalize(p.final_url or p.url) not in seen and normalize(p.url) not in seen]
        if zero and len(zero) >= max(3, len(idx) * 0.1):
            cont.add("gsc-zero-impressions", "medium", f"{len(zero):,} indexable pages had no search impressions in the export period", "A page with zero impressions is either not indexed or not relevant to anything people search. These pages use crawl budget and dilute the site without earning visibility.", "Check them in Search Console's URL Inspection. Improve and re-link the ones that matter; merge, redirect or noindex thin ones.", evidence=[p.url for p in zero[:8]], affected_count=len(zero), pages=[p.url for p in zero[:300]], effort="medium", group=grp)

    summary.update({"top_pages": sorted(site_rows, key=lambda r: -r["clicks"])[:10], "top_queries": sorted(gq, key=lambda r: -r["clicks"])[:10]})
    return {"technical": tech, "content": cont, "summary": summary}
