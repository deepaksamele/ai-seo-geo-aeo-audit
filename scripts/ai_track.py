#!/usr/bin/env python3
"""Monthly AI visibility tracking log (free, no API keys).

Keeps one folder per client with the fixed prompt set and a history of checks, so a one-time
GEO audit becomes a monthly share-of-voice report.

    python ai_track.py init   --client acme --brand "Acme" --domain acme.com --competitors "Beta,Gamma" --prompts prompts.txt
    python ai_track.py prompts --client acme
    python ai_track.py log    --client acme --prompt "best crm for small business india" --engine google-ai-overview \
                              --mentioned yes --cited no --competitors-seen "Beta" --note "..."
    python ai_track.py report --client acme [--months 6]

Data lives in --dir (default: ./ai-visibility-tracking). Checks are logged by Claude after a
WebSearch / manual look at an answer engine; results are a spot-check sample, not full tracking.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

FIELDS = ["date", "prompt", "engine", "mentioned", "cited", "competitors_seen", "note"]


def folder(a) -> Path:
    return Path(a.dir) / a.client


def yes(v: str) -> bool:
    return str(v).strip().lower() in ("y", "yes", "true", "1")


def cmd_init(a) -> None:
    d = folder(a)
    d.mkdir(parents=True, exist_ok=True)
    prompts = []
    if a.prompts:
        prompts = [l.strip() for l in Path(a.prompts).read_text(encoding="utf-8").splitlines() if l.strip()]
    (d / "prompts.txt").write_text("\n".join(prompts) + ("\n" if prompts else ""), encoding="utf-8")
    meta = {"client": a.client, "brand": a.brand, "domain": a.domain,
            "competitors": [c.strip() for c in (a.competitors or "").split(",") if c.strip()], "created": date.today().isoformat()}
    (d / "client.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    hist = d / "history.csv"
    if not hist.exists():
        with hist.open("w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerow(FIELDS)
    print(json.dumps({"ok": True, "dir": str(d), "prompts": len(prompts)}))


def cmd_prompts(a) -> None:
    d = folder(a)
    print(json.dumps({"client": json.loads((d / "client.json").read_text(encoding="utf-8")),
                      "prompts": [l for l in (d / "prompts.txt").read_text(encoding="utf-8").splitlines() if l.strip()]}, indent=1))


def cmd_log(a) -> None:
    hist = folder(a) / "history.csv"
    if not hist.exists():
        raise SystemExit(f"Run init first: {hist} missing")
    with hist.open("a", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerow([a.date or date.today().isoformat(), a.prompt, a.engine,
                                 "yes" if yes(a.mentioned) else "no", "yes" if yes(a.cited) else "no",
                                 a.competitors_seen or "", a.note or ""])
    print(json.dumps({"ok": True}))


def cmd_report(a) -> None:
    d = folder(a)
    meta = json.loads((d / "client.json").read_text(encoding="utf-8"))
    rows = list(csv.DictReader((d / "history.csv").open(encoding="utf-8")))
    by_month: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_month[r["date"][:7]].append(r)
    months = sorted(by_month)[-a.months:]
    md = [f"# AI visibility: {meta['brand']} ({meta['domain']})", "",
          "Spot-check sample of answer engines for a fixed prompt set. Not exhaustive tracking.", "",
          "| Month | Checks | Brand mentioned | Domain cited | Top competitor seen |", "|---|---|---|---|---|"]
    for m in months:
        rs = by_month[m]
        n = len(rs)
        ment = sum(yes(r["mentioned"]) for r in rs)
        cit = sum(yes(r["cited"]) for r in rs)
        comp = Counter(c.strip() for r in rs for c in r["competitors_seen"].split(",") if c.strip())
        top = ", ".join(f"{c} ({k})" for c, k in comp.most_common(2)) or "-"
        md.append(f"| {m} | {n} | {ment}/{n} ({round(100 * ment / n)}%) | {cit}/{n} ({round(100 * cit / n)}%) | {top} |")
    if months:
        last = by_month[months[-1]]
        lost = [r["prompt"] for r in last if not yes(r["mentioned"])]
        md += ["", f"## Prompts where {meta['brand']} is missing ({months[-1]})", ""] + [f"- {p}" for p in dict.fromkeys(lost)]
    text = "\n".join(md) + "\n"
    out = d / f"report-{months[-1] if months else 'empty'}.md"
    out.write_text(text, encoding="utf-8")
    print(text)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default="ai-visibility-tracking")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init"); p.add_argument("--client", required=True); p.add_argument("--brand", required=True)
    p.add_argument("--domain", required=True); p.add_argument("--competitors"); p.add_argument("--prompts")
    p = sub.add_parser("prompts"); p.add_argument("--client", required=True)
    p = sub.add_parser("log"); p.add_argument("--client", required=True); p.add_argument("--prompt", required=True)
    p.add_argument("--engine", required=True); p.add_argument("--mentioned", required=True); p.add_argument("--cited", required=True)
    p.add_argument("--competitors-seen"); p.add_argument("--note"); p.add_argument("--date")
    p = sub.add_parser("report"); p.add_argument("--client", required=True); p.add_argument("--months", type=int, default=6)
    a = ap.parse_args()
    {"init": cmd_init, "prompts": cmd_prompts, "log": cmd_log, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    main()
