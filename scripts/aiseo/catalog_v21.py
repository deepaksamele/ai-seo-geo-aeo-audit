"""Client-facing explanations for the v2.1 checks: rendering, mobile, lab Core Web Vitals, Search Console
and pagination canonicals."""

_DEV = "Developer"
_CONTENT = "Content team"
_RENDER_REF = "https://developers.google.com/search/docs/crawling-indexing/javascript/javascript-seo-basics"
_GSC_REF = "https://support.google.com/webmasters/answer/7576553"
_CWV_REF = "https://web.dev/articles/vitals"


def _e(group, what, why_long, impact, steps, verify, owner=_DEV, ref=_RENDER_REF):
    return {"group": group, "what": what, "why_long": why_long, "business_impact": impact, "steps": steps, "verify": verify, "owner": owner, "ref": ref}


CHECKS = {
    "pagination-canonical-to-first": _e(
        "Indexability",
        "We found every paginated page (/page/2/, ?page=3 and similar) and checked whether its canonical tag points back at page 1.",
        "Google's guidance is that each page in a series should canonicalise to itself. When page 2, 3 and onward say 'the real version is page 1', Google treats them as duplicates and may stop crawling them. The products, posts or listings that are linked only from those deeper pages then lose their path into the index.",
        "Older products and articles drop out of search because Google stops following the pages that link to them.",
        ["Open a paginated URL from the evidence and view source; note the canonical tag.", "WordPress (Yoast, Rank Math): make sure no custom code or theme filter rewrites the canonical on archive pages; both plugins self-canonicalise pagination by default.", "Shopify and custom templates: output a canonical equal to the current page URL including the page parameter.", "Give each paginated page a unique title, for example 'Shoes, page 2 of 8'."],
        "View source on page 2 of a category; the canonical shows the page 2 URL. URL Inspection in Search Console reports the user-declared canonical as the same URL.",
        ref="https://developers.google.com/search/docs/specialty/ecommerce/pagination-and-incremental-page-loading"),
    "render-noindex-js": _e(
        "Rendering",
        "We loaded each sampled template in a real Chromium browser and compared the robots meta tag after JavaScript ran with the one in the raw HTML.",
        "Google reads the raw HTML first and then renders the page. If the rendered page carries noindex, Google honours it and removes the page, even though the source code looks fine. This usually comes from a tag manager rule, a consent or A/B testing script, or a front-end framework default.",
        "Pages can disappear from Google with no visible cause in the source code, taking their traffic and leads with them.",
        ["Open the page in Chrome, then DevTools > Elements and search for 'robots' to see the rendered tag.", "Check Google Tag Manager for tags that write meta elements.", "Check the front-end framework's head manager (Next.js metadata, React Helmet, Nuxt useHead) for a default noindex.", "Remove the client-side rule and set the intended value on the server."],
        "Use URL Inspection > Test live URL in Search Console and open 'View tested page > HTML'; the rendered robots tag no longer says noindex."),
    "render-js-content": _e(
        "Rendering",
        "We loaded each sampled template in headless Chromium on a phone screen and compared the words visible after JavaScript ran with the words in the raw HTML the crawler received.",
        "Google indexes in two waves: the raw HTML right away, then a rendered version when rendering capacity allows, sometimes days later. AI crawlers from OpenAI, Perplexity and Anthropic do not run JavaScript at all. Content that only appears after scripts run is indexed late by Google and is invisible to AI answer engines.",
        "Slower indexing of new pages and no chance of being quoted in ChatGPT, Perplexity or Claude answers for the affected content.",
        ["Identify the component that loads the missing text (often a page builder widget, tabs, product description loaded by API, or a single-page app route).", "Switch that template to server-side rendering or static generation (Next.js, Nuxt and SvelteKit support it natively).", "If a rebuild is not possible, use a pre-rendering service so bots receive full HTML.", "For tabs and accordions, keep the text in the HTML and only hide it with CSS."],
        "Run curl on the URL (or View Source in the browser) and search for a sentence from the main content; it should be there before any script runs."),
    "render-js-links": _e(
        "Rendering",
        "We counted the internal links in the raw HTML and again after JavaScript ran on each sampled template.",
        "Crawlers discover pages by following <a href> links in the HTML. Menus, related products, pagination and filters that are built by scripts (or use onclick handlers instead of href) hide those paths from crawlers that do not render, and slow discovery even for Google.",
        "Deeper pages are found late, get less internal authority and rank lower than they could.",
        ["Compare View Source with the rendered page for the navigation and related-content blocks.", "Render menus and link lists on the server as plain <a href='...'> elements.", "Replace buttons and onclick navigation with real links.", "Keep 'load more' pagination backed by crawlable ?page=N URLs."],
        "View Source shows the menu and related-content links as <a href> tags."),
    "render-js-h1": _e(
        "Rendering",
        "We checked whether the H1 heading exists in the raw HTML or appears only after JavaScript runs.",
        "The H1 tells crawlers what the page is about. When scripts write it, AI crawlers and Google's first indexing pass see a page without a main heading.",
        "Weaker topical signal for the page in search and AI answers.",
        ["Find the component that outputs the page heading.", "Render it on the server as an <h1> element.", "Keep one H1 per page that matches the main topic."],
        "View Source shows the <h1> with the page's main heading."),
    "render-js-title": _e(
        "Rendering",
        "We compared the <title> in the raw HTML with the title after JavaScript ran.",
        "Search engines may use either title, and AI crawlers only see the raw one. A script that rewrites the title makes the search snippet unpredictable and can show a generic or placeholder title.",
        "Lower click-through from search when the wrong title is shown.",
        ["Find the script or head manager that sets document.title.", "Output the final title from the server.", "Remove client-side overrides."],
        "View Source and the browser tab show the same title."),
    "render-js-canonical": _e(
        "Rendering",
        "We compared the canonical tag in the raw HTML with the canonical after JavaScript ran.",
        "Google says the canonical should not be changed by JavaScript; when raw and rendered canonicals differ it may ignore both or pick the wrong one. This can merge distinct pages into one URL or keep duplicates in the index.",
        "Pages can be dropped in favour of the wrong URL, losing their rankings.",
        ["Find where the canonical is set in the template and where a script changes it.", "Keep exactly one canonical tag, written on the server.", "Remove plugins or tag manager rules that inject a second one."],
        "View Source and DevTools > Elements show the same single canonical URL."),
    "render-js-schema": _e(
        "Rendering",
        "We counted JSON-LD blocks in the raw HTML and in the rendered page.",
        "Google can read structured data that scripts inject, but AI crawlers, Bing in many cases and most validators only read the raw HTML. Entity and product facts added through Google Tag Manager are therefore lost to them.",
        "AI answer engines miss the business, product and FAQ facts the markup was meant to supply.",
        ["Move the JSON-LD from Tag Manager or client scripts into the page template or SEO plugin.", "Confirm it validates in the Rich Results Test."],
        "View Source shows the <script type='application/ld+json'> blocks."),
    "render-js-errors": _e(
        "Rendering",
        "We recorded uncaught JavaScript errors while each sampled template loaded in Chromium.",
        "Script errors can stop menus, forms, sliders, analytics and lazy-loaded content from working. Renderers also stop executing a script at the first error, so content after it may never appear to Google.",
        "Broken features for visitors and possibly missing content for Google.",
        ["Open the page in Chrome and check DevTools > Console.", "Fix or remove the failing script (often an outdated plugin or a third-party tag).", "Re-test on a phone-sized screen."],
        "The console shows no red errors on page load."),
    "render-broken-resources": _e(
        "Rendering",
        "We recorded same-site files (scripts, styles, fonts, images) that returned an error while each sampled template loaded.",
        "Missing files break layout and features and waste crawl requests. A missing CSS or JS file can make the page look broken to Google's renderer.",
        "Pages that look or behave broken, and wasted crawl budget.",
        ["Open DevTools > Network, reload, and filter by status 4xx/5xx.", "Restore the missing file or remove the reference from the template.", "Clear caches and re-test."],
        "The Network tab shows no failed same-site requests."),
    "mobile-horizontal-scroll": _e(
        "Mobile",
        "We loaded each sampled template on a 412px-wide phone screen and measured whether the page is wider than the screen.",
        "Google indexes the mobile version of every page. Content that overflows the screen forces sideways scrolling, which is one of the classic mobile-usability failures and makes visitors leave.",
        "Higher bounce rate on phones and a poorer page experience signal.",
        ["Open the page in Chrome DevTools device mode at 412px.", "Find the element named in the evidence (often a table, image, embed or a fixed-width container).", "Give it max-width:100% and height:auto, or wrap wide tables in a horizontally scrolling container.", "Check page-builder sections for fixed pixel widths."],
        "At 412px width the page does not scroll sideways."),
    "mobile-small-text": _e(
        "Mobile",
        "We measured the computed font size of visible text blocks on a phone screen and flagged templates where more than a quarter are below 12px.",
        "Text smaller than 12px is hard to read on a phone. Visitors pinch-zoom or leave, and accessibility suffers.",
        "Lower engagement and conversions from mobile visitors.",
        ["Set the base body font to 16px on mobile.", "Avoid scaling captions, footers and labels below 12px.", "Use relative units (rem) so text respects user settings."],
        "In DevTools device mode, body text computes to 16px and nothing visible is under 12px."),
    "mobile-tap-targets": _e(
        "Mobile",
        "We measured every visible button, link and form field on a phone screen and counted those smaller than 24 by 24 CSS pixels, ignoring links inside running text.",
        "WCAG 2.2 sets 24px as the minimum target size and Google recommends 48px. Small, crowded targets cause mis-taps on menus, icons and forms.",
        "Frustrated mobile visitors, fewer form fills and fewer click-to-call taps.",
        ["Increase padding on icon links, social icons, menu items and buttons.", "Keep at least 8px between adjacent targets.", "Re-test the header, footer and forms on a real phone."],
        "Re-run the audit; the share of small targets falls below 15%."),
    "mobile-zoom-disabled": _e(
        "Mobile",
        "We read the viewport meta tag on each sampled template.",
        "user-scalable=no or maximum-scale=1 stops visitors from zooming. That fails WCAG 1.4.4 and makes the site unusable for people who need larger text.",
        "Accessibility complaints and lost visitors with low vision.",
        ["Change the viewport tag to <meta name='viewport' content='width=device-width, initial-scale=1'>."],
        "Pinch-zoom works on a phone."),
    "lab-cwv-poor": _e(
        "Core Web Vitals",
        "We loaded each sampled template in Chromium on an emulated mid-range phone with Lighthouse's mobile throttling (4x slower CPU, 150 ms latency, 1.6 Mbps) and measured LCP, CLS and total blocking time.",
        "Core Web Vitals are part of Google's page experience signals, and speed directly drives conversion: each extra second on mobile costs a noticeable share of visitors. Poor lab numbers almost always mean real visitors on average phones wait too long.",
        "Lost mobile visitors and leads, and a weaker page experience signal in Google.",
        ["LCP: cache full pages, use a CDN, compress and resize the hero image, preload it and give it fetchpriority='high', cut render-blocking CSS and JS.", "TBT: defer or remove heavy scripts, chat widgets and unused third-party tags.", "CLS: set width and height on images and embeds, reserve space for banners and cookie bars, preload web fonts.", "Re-measure after each change."],
        "Re-run the audit or PageSpeed Insights; LCP under 2.5 s, CLS under 0.1 and TBT under 200 ms.", ref=_CWV_REF),
    "lab-cwv-needs-improvement": _e(
        "Core Web Vitals",
        "We measured LCP, CLS and total blocking time for each sampled template on a throttled mobile profile.",
        "The pages are not failing but fall short of Google's 'good' thresholds on an average phone.",
        "Some mobile visitors leave before the page is usable.",
        ["Work on the metric named in the evidence.", "Start with the hero image and third-party scripts; they are the usual cause."],
        "LCP under 2.5 s, CLS under 0.1 and TBT under 200 ms in a re-test.", ref=_CWV_REF),
    "lab-cwv": _e(
        "Core Web Vitals",
        "We measured LCP, CLS and total blocking time on a throttled mobile profile.",
        "Good lab vitals mean pages load quickly and stay stable on an average phone.",
        "Fast pages that keep mobile visitors.",
        ["No action needed; re-test after redesigns and new plugins."],
        "Keep the numbers under the thresholds in future audits.", ref=_CWV_REF),
    "lab-page-weight": _e(
        "Core Web Vitals",
        "We totalled every byte each sampled template downloaded on first load.",
        "Pages over 3 MB are slow on mobile data and expensive for visitors on metered plans.",
        "Slower loads and more abandoned visits on mobile.",
        ["Convert images to WebP or AVIF and resize them to their displayed size.", "Lazy-load below-the-fold images and videos.", "Remove unused fonts, icon packs and scripts."],
        "The template downloads under 2 MB in a re-test.", ref=_CWV_REF),
    "lab-request-count": _e(
        "Core Web Vitals",
        "We counted the network requests each sampled template makes on first load.",
        "Each request costs time on a mobile connection. Very high counts usually mean many plugins each loading their own files, or many third-party tags.",
        "Slower loads, especially on mobile.",
        ["Turn on CSS and JS combining in the caching plugin or build tool.", "Remove plugins and tags that are no longer used.", "Self-host fonts."],
        "Under 80 requests in a re-test.", ref=_CWV_REF),
    "lab-ttfb-slow": _e(
        "Core Web Vitals",
        "We measured how long the server took to start sending the page on a throttled mobile connection.",
        "Every other metric waits for the first byte. A slow server response is usually missing page caching, an overloaded host or slow database queries.",
        "Every page feels slow, whatever the front-end optimisation.",
        ["Enable full-page caching (WP Rocket, LiteSpeed Cache, host cache).", "Put a CDN with HTML caching in front of the site.", "Upgrade hosting if the cache is already on."],
        "Time to first byte under 800 ms in PageSpeed Insights.", owner="Hosting / DevOps", ref="https://web.dev/articles/ttfb"),
    "gsc-traffic-pages-at-risk": _e(
        "Search Console",
        "We matched every page that earned clicks in the supplied Search Console export with its crawled status, robots directives, redirects and canonical tag.",
        "These pages are already bringing visitors from Google. If they now return errors, carry noindex, redirect or canonicalise elsewhere, Google will drop them and the traffic goes with them. Sometimes that is intended (a planned migration); often it is a mistake nobody noticed.",
        "Direct loss of existing organic traffic and the leads or sales it brings.",
        ["Go through the list from the highest clicks down.", "If the page should stay: remove noindex, fix the error and make the canonical point to itself.", "If it was replaced: confirm a 301 points to the closest equivalent and update internal links.", "Request indexing in URL Inspection for fixed pages."],
        "URL Inspection shows each fixed page as indexed with a self-referencing canonical; clicks hold steady in the next export.", ref=_GSC_REF),
    "gsc-pages-not-crawled": _e(
        "Search Console",
        "We compared the pages listed in the Search Console export with the pages the crawler reached by following links from the homepage.",
        "Pages Google shows in search but that no internal link reaches are orphans. They lose internal authority and slowly drift down; some are old URLs that should redirect.",
        "Rankings for these pages decline over time and visitors on them find no path to the rest of the site.",
        ["Check whether each URL is still a live, wanted page.", "Link live pages from the right hub, category or navigation.", "301-redirect retired pages to the best current page."],
        "A re-audit with the same export no longer lists the pages.", owner=_CONTENT, ref=_GSC_REF),
    "gsc-low-ctr": _e(
        "Search Console",
        "For every page and query on page one with at least 200 impressions, we compared the click-through rate with the typical rate for its position.",
        "Ranking on page one but earning half the expected clicks means searchers see the result and choose another. The title and description are the main levers, and they are quick to change.",
        "Clicks already within reach are going to competitors.",
        ["Look up the main queries for the page in Search Console.", "Rewrite the title to lead with the query and a clear benefit, under 60 characters.", "Rewrite the meta description as a direct answer plus a reason to click, under 155 characters.", "Add review, FAQ or product schema where it fits, for richer snippets."],
        "CTR for the page rises in Search Console 4 to 6 weeks after the change.", owner=_CONTENT, ref=_GSC_REF),
    "gsc-striking-distance": _e(
        "Search Console",
        "We listed pages and queries with an average position between 8 and 20 and at least 100 impressions.",
        "These pages are on the edge of page one. Moving into the top five multiplies clicks, and because Google already sees them as relevant they are the cheapest rankings to win.",
        "The fastest organic traffic growth available from existing pages.",
        ["Add a section that fully answers the query, with the query wording in an H2 and the first paragraph.", "Add internal links from strong related pages using descriptive anchors.", "Refresh statistics, prices and dates.", "Add FAQ content for related questions."],
        "Average position for the listed queries improves in Search Console over the next 4 to 8 weeks.", owner=_CONTENT, ref=_GSC_REF),
    "gsc-question-queries": _e(
        "Search Console",
        "We picked out question-style searches (how, what, why, can, kya, kaise...) that the site already appears for.",
        "Question queries are exactly what AI Overviews, ChatGPT and Perplexity answer. A short direct answer on the matching page is the passage they quote.",
        "More AI citations and featured snippets from demand the site already touches.",
        ["Map each question to the best page.", "Add an H2 phrased as the question and a 40 to 60 word answer right under it.", "Group related questions into an FAQ section with FAQPage schema where appropriate."],
        "The page wins a featured snippet or AI citation for the question in a later check.", owner=_CONTENT, ref="https://developers.google.com/search/docs/appearance/ai-features"),
    "gsc-zero-impressions": _e(
        "Search Console",
        "We compared every indexable crawled page with the pages in the Search Console export (run only when the export is complete, under 1,000 rows).",
        "Pages with no impressions are either not indexed or not relevant to anything people search. Large numbers of them dilute the site and use crawl budget.",
        "Effort spent on pages that bring no visitors, and a weaker overall quality signal.",
        ["Inspect a sample in URL Inspection to see whether they are indexed.", "Improve and internally link the pages that matter.", "Merge, redirect or noindex thin and duplicate pages."],
        "A later export shows impressions for the improved pages.", owner=_CONTENT, ref=_GSC_REF),
}
