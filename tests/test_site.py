"""Static site replay, offline links and publish-path checks. No browser or network needed."""
from html.parser import HTMLParser
import json
from pathlib import Path
import struct
import sys
import unittest
from urllib.parse import urljoin, urldefrag
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build_site as site


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags = []
        self.text = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.text.append(data)


class Site(unittest.TestCase):
    def check_pages(self, files, base=""):
        origin = base or "https://offline.invalid/"
        docs = {name: Page(data.decode()) for name, data in files.items() if name.endswith(".html")}
        self.assertEqual(len(docs), len(site.PAGES))
        urls = {origin + (name.removesuffix("index.html") if base else name): name for name in files}
        inbound = set()
        canonical = set()
        ids = {}
        for name, doc in docs.items():
            values = [a["id"] for _, a in doc.tags if "id" in a]
            self.assertEqual(len(values), len(set(values)))
            ids[name] = set(values)
        for name, doc in docs.items():
            self.assertEqual(sum(t == "h1" for t, _ in doc.tags), 1)
            self.assertEqual(sum(t == "title" for t, _ in doc.tags), 1)
            self.assertTrue(any(a.get("name") == "description" and a.get("content") for _, a in doc.tags))
            self.assertIn(site.VERSION, "".join(doc.text))
            url = origin + (name.removesuffix("index.html") if base else name)
            if name == "404.html" and base:
                url = origin + "lost/nested/route/"
            for tag, attrs in doc.tags:
                if tag == "img":
                    self.assertIn("alt", attrs)
                if attrs.get("rel") == "canonical":
                    self.assertEqual(attrs["href"], url)
                    canonical.add(url)
                dest = attrs.get("href") or attrs.get("src")
                if attrs.get("property") == "og:image":
                    dest = attrs["content"]
                if dest is None:
                    continue
                if dest.startswith("https://doi.org/"):
                    self.assertEqual(tag, "a")
                    continue
                if not base:
                    self.assertFalse(dest.startswith(("/", "https:", "http:")))
                target, fragment = urldefrag(urljoin(url, dest))
                if target == url and name == "404.html":
                    self.assertIn(fragment, ids[name])
                    continue
                self.assertIn(target, urls, (name, dest))
                path = urls[target]
                if fragment:
                    self.assertIn(fragment, ids[path])
                if tag == "a" and name != path:
                    inbound.add(path)
        self.assertEqual(set(docs) - inbound, {"404.html"})
        if base:
            parsed = ElementTree.fromstring(files["sitemap.xml"])
            self.assertEqual({e.text for e in parsed.iter() if e.tag.endswith("}loc")}, canonical)
            self.assertEqual(len(canonical), len(docs) - 1)
        else:
            self.assertNotIn("sitemap.xml", files)
            self.assertFalse(canonical)

    def test_offline_replay_and_static_answers(self):
        files = site.outputs()
        for path, data in files.items():
            self.assertEqual((site.SITE / path).read_bytes(), data, path)
            for marker in (b"TangerineExcluded", b"Jetty exclusion sentinel"):
                self.assertNotIn(marker, data)
        self.check_pages(files)
        index = json.loads(files["guide/search.js"].removeprefix(b"window.guideText = ").rstrip(b";\n"))
        self.assertEqual(set(index), set(site.GUIDES))
        self.assertIn("inspect the first row", index["quickstart"])
        self.assertIn("delegated sessions", index["import"])
        trace = json.loads(files["trace.json"])
        self.assertEqual(trace["harbor"], {"passed": 8, "total": 8, "assertions": 14})
        self.assertIsNone(trace["calls"]["held"]["result"])
        page = "".join(Page(files["demo/index.html"].decode()).text)
        for call in trace["calls"].values():
            for ref, message in call.get("evidence", {}).items():
                self.assertIn(ref, page)
                self.assertIn(message["text"], page)
        self.assertIn("No source returned", page)
        self.assertIn("Wait for a signed proof", page)
        self.assertIn("quantity", page)

    def test_hosted_paths(self):
        for origin in ("https://docs.invalid/", "https://docs.invalid/project/"):
            with self.subTest(origin=origin):
                self.check_pages(site.outputs(base=origin), origin)

    def test_published_downloads_and_evidence(self):
        repo = "https://github.com/KaustavShinghal/personal-memory-builder"
        ref = "docs-revision"
        files = site.outputs(base="https://docs.invalid/project/", repo=repo, ref=ref)
        links = {a["href"] for tag, a in Page(files["quickstart/index.html"].decode()).tags if tag == "a"}
        base = f"{repo}/releases/download/v{site.VERSION}/"
        self.assertIn(base + f"personal-memory-builder-{site.VERSION}.zip", links)
        self.assertIn(base + "SHA256SUMS.txt", links)
        self.assertIn(f"{repo}/releases/tag/v{site.VERSION}", links)
        self.assertIn(f"{repo}/blob/{ref}/docs/RESULTS.md", files["evaluation/index.html"].decode())
        if site.VERSION == "1.0.0":
            wheel = base + "personal_memory_builder-1.0.0-py3-none-any.whl"
            self.assertIn(wheel, links)
            readme = (site.ROOT / "README.md").read_text("utf8")
            example = next(line for line in readme.splitlines() if line.startswith("uvx --no-index"))
            self.assertIn(wheel + "#sha256=", example)
            self.assertIn(example, Page(files["quickstart/index.html"].decode()).text)

    def test_asset_bounds(self):
        assets = site.SITE / "assets"
        image = (assets / "social.png").read_bytes()
        self.assertLess(len(image), 1_000_000)
        self.assertEqual(image[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", image[16:24]), (1280, 640))
        for path in assets.glob("*.svg"):
            doc = ElementTree.fromstring(path.read_bytes())
            for el in doc.iter():
                self.assertNotIn(el.tag.split("}")[-1], {"script", "foreignObject"})
                for k, v in el.attrib.items():
                    if k.endswith("href"):
                        self.assertTrue(v.startswith("#"))
        script = (assets / "site.js").read_text("utf-8")
        self.assertNotRegex(script, r"fetch\s*\(|XMLHttpRequest|WebSocket|sendBeacon|localStorage")
        self.assertNotRegex((assets / "site.css").read_text("utf-8"), r"url\s*\(|@import")

    def test_local_font_and_record_switcher(self):
        import re
        import base64
        font = (site.SITE / "assets/font.css").read_text("utf8")
        self.assertEqual(font.count("url("), 1)
        self.assertNotIn("@import", font)
        data = re.findall(r'data:font/woff2;base64,([A-Za-z0-9+/=]+)', font)
        self.assertEqual(len(data), 1)
        self.assertTrue(base64.b64decode(data[0], validate=True).startswith(b"wOF2"))
        self.assertIn("Open Font License", (site.SITE / "assets/OFL.txt").read_text("utf8"))
        page = Page((site.SITE / "index.html").read_text("utf8"))
        for key in ["data-record", "data-state"]:
            self.assertEqual([a[key] for _, a in page.tags if key in a], ["h1", "h2", "h3"])

    def test_reject_untrusted_destinations(self):
        for bad in ("http://host.invalid/", "https://host.invalid/../", "https://x.invalid/?secret=key"):
            with self.assertRaises(ValueError):
                site.outputs(base=bad)
        with self.assertRaises(ValueError):
            site.outputs(repo="https://unverified.invalid")
        with self.assertRaises(ValueError):
            site.generate(site.SITE, base="https://docs.invalid/")


if __name__ == "__main__":
    unittest.main()
