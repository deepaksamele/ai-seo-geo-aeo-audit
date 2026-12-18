"""Rendered-page checks with headless Chromium (Playwright).

For a sample of templates (homepage plus one page per main page type) this loads each page the way a
phone browser does, then compares the rendered DOM with the raw HTML the crawler saw:
  - content, links, H1, title, canonical, robots and JSON-LD that only exist after JavaScript runs
  - mobile usability: horizontal overflow, tiny text, small tap targets, missing viewport scaling
  - lab Core Web Vitals on a throttled mid-range phone (LCP, CLS, TBT, FCP, TTFB, weight, requests),
    used when PageSpeed Insights is not available so performance is still measured
  - JavaScript errors and broken same-site resources
Findings land in the technical and performance categories. Needs `pip install playwright` and
`playwright install chromium`; without them every render check is reported as skipped.
"""

from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlparse

from .business import page_type
from .findings import Collector, weighted_penalty, score_from_penalty

MOBILE = {
    "viewport": {"width": 412, "height": 823},
    "device_scale_factor": 2.625,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": "Mozilla/5.0 (Linux; Android 11; moto g power (2022)) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36 RankSherlock",
}
# Lighthouse's mobile preset: 150 ms RTT, 1.6 Mbps down, 750 kbps up, 4x CPU slowdown.
NETWORK = {"offline": False, "latency": 150, "downloadThroughput": 1.6 * 1024 * 1024 / 8, "uploadThroughput": 750 * 1024 / 8}
CPU_SLOWDOWN = 4
LAB = {"LCP": (2500, 4000), "CLS": (0.1, 0.25), "TBT": (200, 600), "FCP": (1800, 3000), "TTFB": (800, 1800)}

INIT_SCRIPT = """
window.__rs = {lcp: 0, lcpEl: '', cls: 0, longtasks: [], fcp: 0};
try {
  new PerformanceObserver(l => { for (const e of l.getEntries()) { window.__rs.lcp = e.startTime;
    const el = e.element; window.__rs.lcpEl = el ? (el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (el.currentSrc || el.src ? ' ' + (el.currentSrc || el.src).slice(0, 120) : '')) : ''; } })
    .observe({type: 'largest-contentful-paint', buffered: true});
  new PerformanceObserver(l => { for (const e of l.getEntries()) { if (!e.hadRecentInput) window.__rs.cls += e.value; } })
    .observe({type: 'layout-shift', buffered: true});
  new PerformanceObserver(l => { for (const e of l.getEntries()) window.__rs.longtasks.push([e.startTime, e.duration]); })
    .observe({type: 'longtask', buffered: true});
  new PerformanceObserver(l => { for (const e of l.getEntries()) if (e.name === 'first-contentful-paint') window.__rs.fcp = e.startTime; })
    .observe({type: 'paint', buffered: true});
} catch (e) {}
"""

COLLECT_SCRIPT = """
() => {
  const host = location.hostname.replace(/^www\\./, '');
  const q = s => document.querySelector(s);
  const words = ((document.body && document.body.innerText) || '').split(/\\s+/).filter(w => /[\\p{L}\\p{N}]/u.test(w)).length;
  const links = new Set();
  for (const a of document.querySelectorAll('a[href]')) {
    try { const u = new URL(a.getAttribute('href'), location.href);
      if (/^https?:$/.test(u.protocol) && u.hostname.replace(/^www\\./, '') === host) links.add(u.origin + u.pathname); } catch (e) {}
  }
  const vw = window.innerWidth;
  const overflow = Math.max(document.documentElement.scrollWidth, document.body ? document.body.scrollWidth : 0) - vw;
  const wide = [];
  if (overflow > 4) {
    for (const el of document.body.querySelectorAll('*')) {
      const r = el.getBoundingClientRect();
      if (r.right > vw + 4 && r.width > 0 && getComputedStyle(el).position !== 'fixed') {
        wide.push(el.tagName.toLowerCase() + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\\s+/)[0] : '') + ' (' + Math.round(r.right) + 'px)');
        if (wide.length >= 4) break;
      }
    }
  }
  // text that is too small to read on a phone
  let textEls = 0, small = 0;
  const walker = document.createTreeWalker(document.body || document.documentElement, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  while (walker.nextNode()) {
    const t = walker.currentNode; const el = t.parentElement;
    if (!el || seen.has(el) || t.textContent.trim().length < 3) continue;
    seen.add(el);
    const r = el.getBoundingClientRect(); if (r.width === 0 || r.height === 0) continue;
    const cs = getComputedStyle(el); if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    textEls++; if (parseFloat(cs.fontSize) < 12) small++;
    if (textEls > 1500) break;
  }
  // tap targets smaller than 24x24 CSS px (WCAG 2.2 target size), ignoring links inside running text
  const tiny = [];
  let targets = 0;
  for (const el of document.querySelectorAll('a[href], button, input:not([type=hidden]), select, textarea, [role=button]')) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0 || r.bottom < 0) continue;
    const cs = getComputedStyle(el); if (cs.visibility === 'hidden' || cs.display === 'none' || cs.opacity === '0') continue;
    targets++;
    if (el.closest('p, li p, td, blockquote') && el.tagName === 'A') continue;
    if (r.width < 24 || r.height < 24) {
      tiny.push((el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || el.tagName).trim().slice(0, 40) + ' (' + Math.round(r.width) + 'x' + Math.round(r.height) + ')');
    }
  }
  const nav = performance.getEntriesByType('navigation')[0] || {};
  const res = performance.getEntriesByType('resource');
  let bytes = (nav.transferSize || 0); for (const r of res) bytes += (r.transferSize || 0);
  const vp = (q('meta[name=viewport]') || {}).content || '';
  const rs = window.__rs || {};
  const fcp = rs.fcp || 0;
  let tbt = 0; for (const [s, d] of (rs.longtasks || [])) if (s >= fcp) tbt += Math.max(0, d - 50);
  return {
    title: document.title || '',
    h1: [...document.querySelectorAll('h1')].map(h => h.innerText.trim()).filter(Boolean).slice(0, 5),
    canonical: (q('link[rel=canonical]') || {}).href || '',
    robots: ((q('meta[name=robots]') || {}).content || '').toLowerCase(),
    jsonld: document.querySelectorAll('script[type="application/ld+json"]').length,
    words, internal_links: links.size,
    overflow: Math.max(0, Math.round(overflow)), wide,
    text_elements: textEls, small_text: small,
    tap_targets: targets, tiny_targets: tiny.length, tiny_examples: tiny.slice(0, 5),
    viewport: vp,
    lcp: Math.round(rs.lcp || 0), lcp_el: rs.lcpEl || '', cls: Math.round((rs.cls || 0) * 1000) / 1000,
    tbt: Math.round(tbt), fcp: Math.round(fcp), ttfb: Math.round(nav.responseStart || 0),
    bytes, requests: res.length + 1, dom_nodes: document.getElementsByTagName('*').length,
  };
}
"""


def _sample(pages: list, home_url: str, n: int) -> list[str]:
    html = [p for p in pages if p.status == 200 and "text/html" in (p.content_type or "") and p.depth < 99]
    chosen = [home_url]
    by_type: dict = {}
    for p in sorted(html, key=lambda p: (p.depth, -p.word_count)):
        t = page_type(p.url, p)
        if t in ("home", "cart", "search", "legal", "pagination", "tag", "author") or p.url == home_url:
            continue
        by_type.setdefault(t, []).append(p.url)
    order = ["product", "category", "service", "location", "article", "landing", "pricing", "about", "contact", "faq", "blog-index", "other"]
    # round-robin across types so a small sample still covers every template
    i = 0
    while len(chosen) < n and any(by_type.get(t) for t in order):
        t = order[i % len(order)]
        if by_type.get(t):
            u = by_type[t].pop(0)
            if u not in chosen:
                chosen.append(u)
        i += 1
    return chosen[:n]


def _load(browser, url: str, throttle: bool, timeout_ms: int) -> dict:
    """One page load. Content pass: fast network, waits for text to appear. Lab pass: throttled phone."""
    ctx = browser.new_context(**MOBILE, ignore_https_errors=True)
    ctx.add_init_script(INIT_SCRIPT)
    page = ctx.new_page()
    errors: list[str] = []
    failed: list[str] = []
    host = urlparse(url).netloc.replace("www.", "")
    page.on("pageerror", lambda exc: errors.append(str(exc)[:160]))
    page.on("response", lambda r: failed.append(f"{r.status} {r.url[:140]}") if r.status >= 400 and urlparse(r.url).netloc.replace("www.", "") == host else None)
    try:
        if throttle:
            cdp = ctx.new_cdp_session(page)
            cdp.send("Network.enable")
            cdp.send("Network.emulateNetworkConditions", NETWORK)
            cdp.send("Emulation.setCPUThrottlingRate", {"rate": CPU_SLOWDOWN})
        resp = page.goto(url, wait_until="load", timeout=timeout_ms)
        try:  # client-rendered apps paint after load: wait for real text (or, throttled, for a paint)
            page.wait_for_function("document.body && document.body.innerText.trim().length > 80" if not throttle else "window.__rs && window.__rs.lcp > 0", timeout=25000 if throttle else 12000)
        except Exception:
            pass
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass
        page.wait_for_timeout(1200)
        data = page.evaluate(COLLECT_SCRIPT)
        data.update({"url": url, "ok": True, "status": resp.status if resp else 0, "js_errors": errors[:5], "failed": failed[:8]})
        if not throttle:
            data["html"] = page.content()
        return data
    except Exception as exc:
        return {"url": url, "ok": False, "error": exc.__class__.__name__ + ": " + str(exc)[:160]}
    finally:
        ctx.close()


LAB_KEYS = ("lcp", "lcp_el", "cls", "tbt", "fcp", "ttfb", "bytes", "requests")


def render_pages(urls: list[str], log=print, timeout_ms: int = 45000, lab: bool = True) -> tuple[list[dict], Optional[str]]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return [], "playwright not installed (pip install playwright && playwright install chromium)"
    results = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            for i, url in enumerate(urls):
                log(f"  render {i + 1}/{len(urls)}: {url}")
                data = _load(browser, url, throttle=False, timeout_ms=timeout_ms)
                data.pop("html", None)
                if data.get("ok") and lab:
                    labd = _load(browser, url, throttle=True, timeout_ms=60000)
                    if labd.get("ok"):
                        data.update({k: labd.get(k) for k in LAB_KEYS})
                        data["no_paint"] = not labd.get("fcp")
                    else:
                        data.update({"lcp": 0, "fcp": 0, "no_paint": True, "lab_error": labd.get("error")})
                results.append(data)
            browser.close()
    except Exception as exc:  # browser missing or failed to launch
        return results, f"Chromium could not start ({exc.__class__.__name__}); run: playwright install chromium"
    return results, None


class RenderFetchParse:
    """Crawler hook for JavaScript-built sites: fetch the raw response for status and headers, then load the
    page in Chromium and parse the rendered DOM with the normal page parser. One browser per worker thread."""

    def __init__(self, fetcher, timeout_ms: int = 30000):
        import threading

        self.fetcher = fetcher
        self.timeout_ms = timeout_ms
        self.local = threading.local()
        self.rendered = 0
        self.failed = 0

    def _browser(self):
        if getattr(self.local, "browser", None) is None:
            from playwright.sync_api import sync_playwright

            self.local.pw = sync_playwright().start()
            self.local.browser = self.local.pw.chromium.launch(headless=True)
        return self.local.browser

    def __call__(self, url: str, depth: int):
        from .page import parse_page

        resp = self.fetcher.get(url, cache=False)
        raw_html = resp.text if resp.is_html else ""
        raw = parse_page(url, resp.final_url or url, resp.status, raw_html, resp.headers, resp.elapsed_ms, len(resp.content), depth, resp.redirect_chain)
        raw.error = resp.error
        if resp.status != 200 or not resp.is_html:
            return raw
        try:
            d = _load(self._browser(), resp.final_url or url, throttle=False, timeout_ms=self.timeout_ms)
        except Exception as exc:
            d = {"ok": False, "error": str(exc)[:120]}
        if not d.get("ok") or not d.get("html"):
            self.failed += 1
            return raw
        self.rendered += 1
        page = parse_page(url, resp.final_url or url, resp.status, d["html"], resp.headers, resp.elapsed_ms, len(resp.content), depth, resp.redirect_chain)
        page.error = resp.error
        if raw.full_word_count < max(40, page.full_word_count * 0.3):
            page.render_hint = "client-side rendered (content needs JavaScript)"
        page.raw_word_count = raw.full_word_count
        page.raw_link_count = len(set(raw.internal_links or []))
        return page


def _rate(metric: str, v: Optional[float]) -> str:
    if v is None:
        return "n/a"
    good, poor = LAB[metric]
    return "good" if v is not None and v <= good else "needs-improvement" if v is not None and v <= poor else "poor"


def analyze_render(pages: list, home_url: str, n: int = 8, psi_measured: bool = False, log=print) -> dict:
    """Returns {"technical": Collector, "performance": Collector, "results": [...], "note": str|None}."""
    tech = Collector("technical")
    perf = Collector("performance")
    by_url = {p.url: p for p in pages}
    urls = _sample(pages, home_url, n)
    results, note = render_pages(urls, log=log)
    ok = [r for r in results if r.get("ok")]
    if not ok:
        why = note or "no sampled page rendered"
        for cid, title in (("render-js-content", "Content that needs JavaScript"), ("mobile-render", "Mobile rendering"), ("lab-cwv", "Lab Core Web Vitals")):
            tech.skipped(cid, title, why) if cid != "lab-cwv" else perf.skipped(cid, title, why)
        return {"technical": tech, "performance": perf, "results": results, "note": why, "lab_measured": False}

    # ------------------------------------------------ raw HTML vs rendered DOM
    js_content, js_links, js_h1, js_title, js_canon, js_noindex, js_schema = [], [], [], [], [], [], []
    for r in ok:
        raw = by_url.get(r["url"])
        if raw is None:
            continue
        raw_words = getattr(raw, "raw_word_count", None)
        if raw_words is None:
            raw_words = raw.full_word_count or raw.word_count
        r["raw_words"] = raw_words
        r["raw_links"] = getattr(raw, "raw_link_count", None)
        if r["raw_links"] is None:
            r["raw_links"] = len(set(raw.internal_links or [])) or raw.internal_link_count
        if r["words"] - raw_words >= 50 and r["words"] >= raw_words * 1.5:
            js_content.append(f"{r['url']}: {raw_words:,} words in HTML, {r['words']:,} after JavaScript")
        raw_links = r["raw_links"]
        if r["internal_links"] >= max(raw_links * 1.5, raw_links + 10):
            js_links.append(f"{r['url']}: {raw_links} internal links in HTML, {r['internal_links']} after JavaScript")
        if not raw.h1 and r["h1"]:
            js_h1.append(f"{r['url']}: H1 '{r['h1'][0][:60]}' exists only after JavaScript")
        if raw.title and r["title"] and raw.title.strip() != r["title"].strip():
            js_title.append(f"{r['url']}: HTML '{raw.title[:60]}' vs rendered '{r['title'][:60]}'")
        rc = (r.get("canonical") or "").rstrip("/")
        if rc and rc != (raw.canonical or "").rstrip("/"):
            js_canon.append(f"{r['url']}: HTML canonical '{raw.canonical or 'none'}' vs rendered '{r['canonical']}'")
        if "noindex" in r.get("robots", "") and "noindex" not in (raw.meta_robots or "").lower():
            js_noindex.append(r["url"])
        if r["jsonld"] and not raw.json_ld and not raw.json_ld_errors:
            js_schema.append(f"{r['url']}: {r['jsonld']} JSON-LD blocks injected by JavaScript")

    grp = "Rendering"
    if js_noindex:
        tech.add("render-noindex-js", "critical", f"JavaScript adds noindex to {len(js_noindex)} sampled pages", "The raw HTML says index, but after scripts run the page says noindex. Google renders the page and obeys the rendered noindex, so these pages can vanish from search without anyone seeing it in the source.", "Find the script or tag-manager rule that writes the robots meta tag and remove it, or make the server send the intended value.", evidence=js_noindex, affected_count=len(js_noindex), effort="low", group=grp)
    if js_content:
        tech.add("render-js-content", "high" if len(js_content) >= max(2, len(ok) // 2) else "medium", f"Main content appears only after JavaScript on {len(js_content)} of {len(ok)} sampled templates", "Google renders JavaScript later and with a budget, and ChatGPT, Perplexity and Claude crawlers do not run it at all. Text that is missing from the raw HTML is indexed late by Google and is invisible to AI answer engines.", "Server-render or pre-render the main content (SSR, static generation or a pre-render service) so the text is in the first HTML response.", evidence=js_content[:6], affected_count=len(js_content), effort="high", group=grp)
    elif ok:
        tech.passed("render-js-content", f"Main content is in the raw HTML on all {len(ok)} rendered templates")
    if js_links:
        tech.add("render-js-links", "medium", f"Internal links are added by JavaScript on {len(js_links)} sampled templates", "Crawlers that do not run scripts cannot follow these links, so deeper pages get discovered late or not at all and receive less internal link equity.", "Output navigation, category and related-content links as plain <a href> elements in the server HTML.", evidence=js_links[:6], affected_count=len(js_links), effort="medium", group=grp)
    if js_h1:
        tech.add("render-js-h1", "medium", f"The H1 heading is written by JavaScript on {len(js_h1)} sampled templates", "The page's main topic signal is missing from the raw HTML that AI crawlers and the first indexing pass read.", "Render the H1 on the server.", evidence=js_h1[:6], affected_count=len(js_h1), effort="medium", group=grp)
    if js_title:
        tech.add("render-js-title", "medium", f"JavaScript changes the page title on {len(js_title)} sampled templates", "Search engines may show either version, and AI crawlers only see the raw one. Mismatched titles make the snippet unpredictable.", "Send the final title in the server HTML and stop overwriting it client-side.", evidence=js_title[:6], affected_count=len(js_title), effort="low", group=grp)
    if js_canon:
        tech.add("render-js-canonical", "high", f"JavaScript changes or adds the canonical tag on {len(js_canon)} sampled templates", "Google warns that conflicting canonicals between raw and rendered HTML can be ignored or applied unpredictably, which can consolidate pages into the wrong URL.", "Output one canonical tag in the server HTML and remove any script or plugin that rewrites it.", evidence=js_canon[:6], affected_count=len(js_canon), effort="low", group=grp)
    if js_schema:
        tech.add("render-js-schema", "low", f"Structured data is injected by JavaScript on {len(js_schema)} sampled templates", "Google can read it after rendering, but AI crawlers and many validators only see the raw HTML, so the entity facts are lost to them.", "Print JSON-LD in the server HTML (theme, plugin or server template) instead of via tag manager or client scripts.", evidence=js_schema[:6], affected_count=len(js_schema), effort="low", group=grp)

    # ------------------------------------------------ mobile usability
    grp = "Mobile"
    overflow = [r for r in ok if r["overflow"] > 8]
    if overflow:
        tech.add("mobile-horizontal-scroll", "medium", f"Pages scroll sideways on a phone ({len(overflow)} of {len(ok)} sampled templates)", "Content wider than the screen forces visitors to pan left and right, a classic mobile-usability failure that raises bounce rate.", "Find the element that is too wide (listed in the evidence) and give it max-width:100%, or fix fixed-width tables, images and embeds.", evidence=[f"{r['url']}: {r['overflow']}px too wide; {', '.join(r['wide'][:2])}" for r in overflow[:6]], affected_count=len(overflow), effort="low", group=grp)
    else:
        tech.passed("mobile-horizontal-scroll", "No horizontal scrolling on a 412px phone screen")
    small = [r for r in ok if r["text_elements"] >= 20 and r["small_text"] / r["text_elements"] > 0.25]
    if small:
        tech.add("mobile-small-text", "low", f"Much of the text is under 12px on {len(small)} sampled templates", "Text below 12px is hard to read on a phone and pushes visitors to pinch-zoom or leave.", "Set body text to at least 16px on mobile and avoid shrinking secondary text below 12px.", evidence=[f"{r['url']}: {round(100 * r['small_text'] / r['text_elements'])}% of text blocks under 12px" for r in small[:6]], affected_count=len(small), effort="low", group=grp)
    tiny = [r for r in ok if r["tiny_targets"] >= 6 and r["tap_targets"] and r["tiny_targets"] / r["tap_targets"] > 0.15]
    if tiny:
        tech.add("mobile-tap-targets", "low", f"Many buttons and links are too small to tap on {len(tiny)} sampled templates", "Targets under 24x24px (WCAG 2.2) cause mis-taps, which frustrates visitors and lowers form and click-to-call conversion.", "Give buttons, icon links and menu items at least 24x24px (ideally 48x48px) of tappable area with spacing between them.", evidence=[f"{r['url']}: {r['tiny_targets']} of {r['tap_targets']} targets; e.g. {'; '.join(r['tiny_examples'][:3])}" for r in tiny[:6]], affected_count=len(tiny), effort="low", group=grp)
    zoom_off = [r for r in ok if re.search(r"user-scalable\s*=\s*(no|0)|maximum-scale\s*=\s*1(\.0)?\b", r.get("viewport") or "", re.I)]
    if zoom_off:
        tech.add("mobile-zoom-disabled", "low", f"Pinch-zoom is disabled on {len(zoom_off)} sampled templates", "Blocking zoom is an accessibility failure (WCAG 1.4.4) for visitors who need larger text.", "Remove user-scalable=no and maximum-scale=1 from the viewport meta tag.", evidence=[f"{r['url']}: {r['viewport'][:90]}" for r in zoom_off[:4]], affected_count=len(zoom_off), effort="low", group=grp)
    js_err = [r for r in ok if r.get("js_errors")]
    if js_err:
        tech.add("render-js-errors", "low", f"JavaScript errors on {len(js_err)} sampled templates", "Script errors can stop menus, forms, tracking or lazy-loaded content from working, and some bots stop rendering at the first error.", "Open the page with the browser console and fix the errors listed in the evidence.", evidence=[f"{r['url']}: {r['js_errors'][0]}" for r in js_err[:6]], affected_count=len(js_err), effort="medium", group="Rendering")
    broken = [r for r in ok if r.get("failed")]
    if broken:
        tech.add("render-broken-resources", "low", f"Same-site files fail to load on {len(broken)} sampled templates", "Missing scripts, styles, fonts or images break layout and features and waste crawl requests.", "Fix or remove the references listed in the evidence.", evidence=[f"{r['url']}: {r['failed'][0]}" for r in broken[:6]], affected_count=len(broken), effort="low", group="Rendering")

    # ------------------------------------------------ lab Core Web Vitals
    lab_measured = False
    home = next((r for r in ok if r["url"] == home_url), ok[0])
    if not psi_measured:
        lab_measured = True
        grp = "Core Web Vitals"
        for r in ok:
            if r.get("no_paint"):
                r["lcp"] = 60000  # nothing painted within the 60 s lab budget: worst case, not "unmeasured"

        rated = [(r, {m: _rate(m, v) for m, v in (("LCP", r["lcp"] or None), ("CLS", r["cls"]), ("TBT", r["tbt"]))}) for r in ok]
        poor = [(r, rt) for r, rt in rated if "poor" in rt.values()]
        ni = [(r, rt) for r, rt in rated if "needs-improvement" in rt.values() and "poor" not in rt.values()]

        def ev(r):
            if r.get("no_paint"):
                return f"{r['url']}: nothing appeared on screen within 60 s on a throttled phone (TBT {r.get('tbt', 0)} ms, {round((r.get('bytes') or 0) / 1024):,} KB)"
            return f"{r['url']}: LCP {r['lcp'] / 1000:.1f} s, CLS {r['cls']}, TBT {r['tbt']} ms, {round(r['bytes'] / 1024):,} KB, {r['requests']} requests"

        if poor:
            perf.add("lab-cwv-poor", "high" if len(poor) >= max(2, len(ok) // 2) else "medium", f"Lab Core Web Vitals are poor on {len(poor)} of {len(ok)} sampled templates", "Measured on a throttled mid-range phone (the same conditions Lighthouse uses). Pages this slow lose visitors before they load, and Google uses Core Web Vitals in ranking.", "Fix LCP first (server caching, compressed and preloaded hero image, less render-blocking CSS/JS), then TBT (defer or remove heavy scripts), then CLS (set image and embed dimensions, reserve space for banners).", evidence=[ev(r) for r, _ in poor[:6]] + [f"homepage LCP element: {home.get('lcp_el') or 'n/a'}"], affected_count=len(poor), effort="high", group=grp)
        elif ni:
            perf.add("lab-cwv-needs-improvement", "medium", f"Lab Core Web Vitals need improvement on {len(ni)} of {len(ok)} sampled templates", "Short of the 'good' thresholds on a throttled phone, so real mobile visitors on average networks wait longer than they should.", "Work on the metric named in the evidence: LCP, TBT or CLS.", evidence=[ev(r) for r, _ in ni[:6]], affected_count=len(ni), effort="medium", group=grp)
        else:
            perf.passed("lab-cwv", f"Lab Core Web Vitals are good on all {len(ok)} sampled templates")
        heavy = [r for r in ok if r["bytes"] > 3_000_000]
        if heavy:
            perf.add("lab-page-weight", "medium", f"{len(heavy)} sampled templates download over 3 MB", "Heavy pages are slow on mobile data and cost visitors money on metered plans.", "Compress and resize images, drop unused fonts and scripts, and lazy-load below-the-fold media.", evidence=[f"{r['url']}: {r['bytes'] / 1024 / 1024:.1f} MB in {r['requests']} requests" for r in heavy[:6]], affected_count=len(heavy), effort="medium", group=grp)
        many = [r for r in ok if r["requests"] > 120]
        if many:
            perf.add("lab-request-count", "low", f"{len(many)} sampled templates make over 120 requests", "Every request costs a round trip on mobile; very high counts usually mean too many plugins, fonts or third-party tags.", "Bundle or remove scripts and styles, self-host fonts, and cut unused third-party tags.", evidence=[f"{r['url']}: {r['requests']} requests" for r in many[:6]], affected_count=len(many), effort="medium", group=grp)
        slow_ttfb = [r for r in ok if r["ttfb"] > 1800]
        if slow_ttfb:
            perf.add("lab-ttfb-slow", "medium", f"Server response is slow on {len(slow_ttfb)} sampled templates", "Time to first byte above 1.8 s on a mobile connection delays every other metric.", "Add full-page caching and a CDN, or move to faster hosting.", evidence=[f"{r['url']}: TTFB {r['ttfb']} ms" for r in slow_ttfb[:6]], affected_count=len(slow_ttfb), effort="medium", group=grp)
    return {"technical": tech, "performance": perf, "results": results, "note": note, "lab_measured": lab_measured}


def merge_into(cat: dict, col: Collector) -> dict:
    """Append a Collector's findings and checks to an existing category dict and recompute its score."""
    if not cat:
        return cat
    cat.setdefault("findings", []).extend(f.to_dict() for f in col.findings)
    cat.setdefault("checks", []).extend(col.checks)
    pen = weighted_penalty(cat["findings"])
    cat["penalty"] = pen
    cat["score"] = score_from_penalty(pen)
    cat["pass_count"] = sum(1 for c in cat["checks"] if c["status"] == "pass")
    cat["fail_count"] = sum(1 for c in cat["checks"] if c["status"] == "fail")
    cat["skip_count"] = sum(1 for c in cat["checks"] if c["status"] == "skip")
    return cat
