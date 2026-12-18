"""Offline unit tests. Run: py -m unittest discover -s tests"""

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from ranksherlock import catalog  # noqa: E402
from ranksherlock.crawl import normalize  # noqa: E402
from ranksherlock.findings import Collector, tidy_title, weighted_penalty  # noqa: E402
from ranksherlock.gsc import _num, analyze_gsc, load_export  # noqa: E402
from ranksherlock.page import PageData  # noqa: E402
from ranksherlock.render import _sample, merge_into  # noqa: E402
from ranksherlock.schema_check import ENTITY_TYPES, analyze_schema  # noqa: E402

HOME = "https://example.org/"


def page(url, status=200, **kw):
    p = PageData(url=url, final_url=url, status=status, elapsed_ms=100, size_bytes=1000, content_type="text/html", depth=kw.pop("depth", 1))
    for k, v in kw.items():
        setattr(p, k, v)
    return p


PAGES_CSV = "Top pages,Clicks,Impressions,CTR,Position\n" \
    "https://example.org/,500,10000,5%,1.2\n" \
    "https://example.org/old,120,3000,4%,3.1\n" \
    "https://example.org/blog/a,2,4000,0.05%,3.0\n" \
    "https://example.org/orphan,3,400,0.75%,12.5\n"
QUERIES_CSV = "Top queries,Clicks,Impressions,CTR,Position\n" \
    "how to fix a widget,4,900,0.44%,9.2\n" \
    "example widget,300,5000,6%,1.4\n"


class TestFindings(unittest.TestCase):
    def test_tidy_title_singular(self):
        self.assertEqual(tidy_title("1 pages have no H1"), "1 page has no H1")

    def test_soft_cap(self):
        self.assertLess(weighted_penalty([{"severity": "low"}] * 40), 40)

    def test_catalog_resolves_new_ids(self):
        for cid in ("render-js-content", "mobile-tap-targets", "lab-cwv-poor", "gsc-low-ctr", "pagination-canonical-to-first"):
            self.assertTrue(catalog.lookup(cid).get("why_long"), cid)


class TestSchema(unittest.TestCase):
    def test_organization_subtypes_count(self):
        for t in ("OnlineStore", "EducationalOrganization", "MedicalOrganization", "Corporation", "Dentist", "LocalBusiness"):
            self.assertIn(t, ENTITY_TYPES)

    def test_online_store_is_not_missing_org(self):
        home = page(HOME, depth=0, json_ld=[{"@type": "OnlineStore", "name": "X", "url": HOME, "sameAs": ["https://x.com/x"], "logo": "https://example.org/l.png"}])
        out = analyze_schema([home], HOME)
        ids = {f["id"] for f in out["findings"]}
        self.assertNotIn("schema-no-organization", ids)


class TestGsc(unittest.TestCase):
    def test_num_formats(self):
        self.assertEqual(_num("1,234"), 1234)
        self.assertAlmostEqual(_num("3,45"), 3.45)
        self.assertAlmostEqual(_num("0.75%"), 0.75)

    def test_zip_export_and_findings(self):
        with tempfile.TemporaryDirectory() as d:
            z = Path(d) / "export.zip"
            with zipfile.ZipFile(z, "w") as zf:
                zf.writestr("Pages.csv", PAGES_CSV)
                zf.writestr("Queries.csv", QUERIES_CSV)
            data = load_export(str(z))
            self.assertEqual(len(data["pages"]), 4)
            self.assertEqual(len(data["queries"]), 2)
            pages = [
                page(HOME, depth=0),
                page("https://example.org/old", meta_robots="noindex"),
                page("https://example.org/blog/a"),
            ]
            res = analyze_gsc(str(z), pages, HOME)
            tech = {f.id for f in res["technical"].findings}
            cont = {f.id for f in res["content"].findings}
            self.assertIn("gsc-traffic-pages-at-risk", tech)
            self.assertIn("gsc-pages-not-crawled", tech)
            self.assertIn("gsc-low-ctr", cont)
            self.assertIn("gsc-striking-distance", cont)
            self.assertIn("gsc-question-queries", cont)
            self.assertNotIn("gsc-zero-impressions", cont)


class TestRenderHelpers(unittest.TestCase):
    def test_sample_covers_types(self):
        pages = [page(HOME, depth=0), page("https://example.org/blog/post-one", word_count=900, date_signals=["published"]), page("https://example.org/about"), page("https://example.org/page/2")]
        urls = _sample(pages, HOME, 5)
        self.assertEqual(urls[0], HOME)
        self.assertNotIn("https://example.org/page/2", urls)

    def test_merge_recomputes_score(self):
        cat = Collector("technical").to_dict()
        self.assertEqual(cat["score"], 100)
        c = Collector("technical")
        c.add("render-js-content", "high", "t", "w", "f")
        merge_into(cat, c)
        self.assertLess(cat["score"], 100)
        self.assertEqual(cat["fail_count"], 1)


class TestCrawlNormalize(unittest.TestCase):
    def test_dot_segments(self):
        self.assertEqual(normalize("https://Example.org/a/./b/../c"), normalize("https://example.org/a/c"))


if __name__ == "__main__":
    unittest.main()
