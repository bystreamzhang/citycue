"""Keep publication independent from personal data and mutable network resources."""
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import build
import catalog


class StaticRelease(unittest.TestCase):
    def test_escape_inert_json(self):
        input_data={"cities":[{"name":"</script><script>notActive()</script>"}]}
        html, version=build.render(input_data)
        self.assertNotIn("<script>notActive()", html)
        self.assertIn(r"\u003c/script>", html)
        self.assertRegex(version, r"^[a-f0-9]{16}$")
        self.assertNotEqual(version,build.render({"cities":[]})[1])

    def test_public_package(self):
        with TemporaryDirectory(dir=".") as temp:
            dest=Path(temp)
            build.build(dest)
            self.assertEqual({file.name for file in dest.iterdir()}, {"index.html","version.json","metrics.html"})
            self.assertNotIn("/*RUNS*/",(dest/"metrics.html").read_text("utf8"))
            page=(dest/"index.html").read_text("utf8")
            meta=json.loads((dest/"version.json").read_bytes())
            body=json.loads(re.search(r'id="publicData">(.*?)</script>',page,re.S)[1])
            self.assertEqual(body, {**catalog.load(), **meta})
            self.assertEqual(page,build.render(catalog.load())[0])
            self.assertNotIn('<script src=',page)
            self.assertNotIn("url(wuhan.svg)",page)
            self.assertNotIn('LUOYU_MODEL',page)
            self.assertNotIn('/api/',page)
            self.assertEqual(page.count("fetch("),2)
            self.assertNotIn("/*LATEST_VISIT*/",page)
            self.assertIn("https://busuanzi.9420.ltd/api",page)
            self.assertNotIn("/*TRAFFIC*/",(dest/"metrics.html").read_text("utf8"))
            self.assertNotIn("busuanzi.9420.ltd/api",(dest/"metrics.html").read_text("utf8"))
            self.assertNotIn("tile.openstreetmap",page)
            atlas=json.loads(re.search(r'id="atlasData">(.*?)</script>',page,re.S)[1])
            for name in ("wuhan","fuzhou"):
                self.assertTrue(atlas[name]["water"])
                self.assertTrue(atlas[name]["labels"])
                for layer in ("land","water","park","river","road","minor","rail"):
                    for segment in atlas[name][layer]:
                        self.assertGreaterEqual(len(segment), 3 if layer in ("land","water","park") else 2)
                        for x,y in segment:
                            self.assertTrue(110 < x < 125 and 20 < y < 35)
                for x,y,text,kind,z in atlas[name]["labels"]:
                    self.assertTrue(text and kind in ("district","poi","water","park") and 6<=z<=15)
            self.assertIn("fetch('./version.json'",page)
            self.assertIn("credentials:'omit'",page)
