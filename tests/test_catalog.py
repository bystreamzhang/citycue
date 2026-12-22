"""Maintenance contract tests. Synthetic city data stays in temporary directories."""
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import catalog
from catalog import update as sync
import update

NOW = datetime.fromisoformat("2025-01-02T10:15:00+08:00")
DAY = "2025-01-01"


def item(ident="market", **changes):
    row = dict(id=ident, kind="市集", title="示例市集", place="广场", source="测试源",
               start="2025-01-05", url="https://example.org/item", tags=["美食"], checked=DAY)
    return {**row, **changes}


def city(slug="wuhan", *events):
    return dict(id=slug, name="测试城市", hosts=["example.org"], updated=DAY, events=list(events))


def save(path, data):
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class Contract(unittest.TestCase):
    def test_public_catalogue_hides_editor_state(self):
        payload = catalog.load()
        self.assertIn("wuhan", [c["id"] for c in payload["cities"]])
        for entry in payload["cities"]:
            self.assertEqual(set(entry), {"id", "name", "updated", "events"})
            self.assertEqual(len(entry["events"]), len({e["id"] for e in entry["events"]}))

    def test_missing_optional_fields(self):
        row = catalog.event(item(), ["example.org"], DAY)
        self.assertEqual(row["closed"], [])
        self.assertFalse(row["deadline"])
        self.assertIsNone(row["price"])
        self.assertEqual(row["end"], "")

    def test_invalid_times_and_types(self):
        for fields in (dict(start="2025-02-29"), dict(start="2025-02-01 20:00"),
                       dict(end="2025-01-06T20:00"), dict(end="2024-12-30"), dict(daily=True),
                       dict(checked="2025-01-02"), dict(closed=[True]), dict(closed=[7]),
                       dict(tags=["电影", "电影"]), dict(tags=["免费"]), dict(tags="展览"),
                       dict(price=True), dict(price=float("nan")), dict(price=-1),
                       dict(price=float("inf")), dict(from_price=True), dict(permanent=1),
                       dict(place=""), dict(title="<script>"), dict(extra=None),
                       dict(raw_personal_data="unknown")):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                catalog.event(item(**fields), ["example.org"], DAY)

    def test_unsafe_or_ambiguous_urls(self):
        for url in ("http://example.org/", "https://example.org@evil.net/",
                    "https://example.org:443/", "https://example.org.evil.net/",
                    "javascript:alert(1)", "https://example.org\\@evil.net/",
                    "https://exam\nple.org/", "//example.org/", "https://127.0.0.1/"):
            for key in ("url", "extra"):
                with self.subTest(key=key, url=url), self.assertRaises(ValueError):
                    catalog.event(item(**{key: url}), ["example.org"], DAY)

    def test_ambiguous_or_duplicate_entries(self):
        with self.assertRaises(ValueError):
            catalog.parse(b'{"id":1,"id":2}')
        for bad in (city("foo"), city("wuhan", item(), item("second")),
                    city("wuhan", item(), item(place="不同地点")),
                    dict(city(), hosts=["*.example.org"]), dict(city(), updated="2099-12-30"),
                    dict(city("wuhan", item()), withdrawn=["market"])):
            with self.subTest(city=bad), self.assertRaises(ValueError):
                catalog.validate(bad, "wuhan")

    def test_multiple_shows_different_places_and_times_are_valid(self):
        data = city("wuhan", item(), item("second", place="东广场"), item("third", start="2025-01-06"))
        self.assertEqual(len(catalog.validate(data, "wuhan")["events"]), 3)


class UpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=".")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "wuhan" / "city.json"
        self.delta = self.root / "patch.json"
        save(self.file, city("wuhan", item()))

    def apply(self, delta, slug="wuhan", dry=False):
        save(self.delta, delta)
        return sync.refresh(slug, patch=self.delta, root=self.root, now=NOW, dry_run=dry)

    def read(self):
        return catalog.parse(self.file.read_bytes())

    def test_another_city_needs_no_python_change(self):
        save(self.root / "xian" / "city.json", city("xian"))
        original = self.file.read_bytes()
        with patch.object(sync, "gather", side_effect=AssertionError("manual import cannot fetch")):
            self.assertTrue(self.apply({"events": [item(place="另一座广场")]}, "xian")["written"])
        result = catalog.load(self.root)["cities"]
        self.assertEqual([c["id"] for c in result], ["wuhan", "xian"])
        self.assertEqual(result[1]["events"][0]["place"], "另一座广场")
        self.assertEqual(self.file.read_bytes(), original)
        with self.assertRaises(ValueError):
            sync.refresh("xian", root=self.root)

    def test_path_traversal_rejected(self):
        for slug in ("../wuhan", "wuhan/..", "/wuhan", "..", "WUHAN", ""):
            with self.subTest(slug=slug), self.assertRaises(ValueError):
                sync.refresh(slug, root=self.root)

    def test_import_dry_run_and_repeat(self):
        before = self.file.read_bytes()
        batch = {"events": [item(price=25), item("new", title="第二场")]}
        plan = self.apply(batch, dry=True)
        self.assertEqual((plan["added"], plan["changed"], plan["written"]), (1, 1, False))
        self.assertEqual(before, self.file.read_bytes())
        self.assertTrue(self.apply(batch)["written"])
        after = self.file.read_bytes()
        self.assertNotEqual(before, after)
        self.assertEqual(self.read()["updated"], "2025-01-02")
        self.assertEqual(self.read()["events"][0]["checked"], DAY)
        self.assertFalse(self.apply(batch)["written"])
        self.assertEqual(after, self.file.read_bytes())

    def test_invalid_import_is_all_or_nothing(self):
        before = self.file.read_bytes()
        for delta in ({"events": [item(price=8), item("bad", tags=None)]},
                      {"events": [item(price=12)], "withdrawn": ["market"]},
                      {"events": [item(checked="2024-12-31")]}, {"events": []},
                      {"withdrawn": ["unknown", "unknown"]}, {"hosts": ["other.org"]}):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                self.apply(delta)
            self.assertEqual(before, self.file.read_bytes())

    def test_withdrawal_blocks_resurrection(self):
        self.assertEqual(self.apply({"withdrawn": ["market"]})["removed"], 1)
        self.assertEqual(self.read()["events"], [])
        with self.assertRaises(ValueError):
            self.apply({"events": [item()]})
        self.assertEqual(self.read()["withdrawn"], ["market"])

    def test_permit_withdrawn_before_listing(self):
        permit = "wh-420118512026000255"
        self.apply({"withdrawn": [permit]})
        for ident in (permit, permit + "-2"):
            with self.assertRaises(ValueError):
                self.apply({"events": [item(ident, title="演出")]})

    def test_cancellation_is_scoped_to_exact_film(self):
        eid = "art-library-202501051400"
        save(self.file, city("wuhan", item(eid, title="旧片")))
        with patch.object(sync, "gather", return_value=([], set(), {eid: ["旧片"]}, [])):
            self.assertEqual(sync.refresh("wuhan", root=self.root, now=NOW)["removed"], 1)
        new = item(eid, title="新片")
        self.assertTrue(self.apply({"events": [new]})["written"])
        with self.assertRaises(ValueError):
            self.apply({"events": [item(eid, title="旧片")]})
        self.assertEqual(self.read()["events"][0]["title"], "新片")

    def test_failed_sites_do_not_erase_content(self):
        before = self.file.read_bytes()
        with patch.object(sync, "gather", return_value=([], set(), {}, ["timeout"])):
            stats = sync.refresh("wuhan", root=self.root, now=NOW)
        self.assertEqual(stats["accepted"], 0)
        self.assertFalse(stats["written"])
        self.assertEqual(before, self.file.read_bytes())

    def test_partial_success_and_duplicates(self):
        batch = [None, item("danger", url="https://unknown.org/"),
                 item("copy"), item("new", title="音乐"), item("new", title="音乐")]
        with patch.object(sync, "gather", return_value=(batch, set(), {}, [])):
            stats = sync.refresh("wuhan", root=self.root, now=NOW)
        self.assertEqual(stats["added"], 1)
        self.assertEqual(len(stats["sources"]), 4)
        self.assertEqual([e["id"] for e in self.read()["events"]], ["market", "new"])

    def test_crawler_exception_isolated(self):
        with patch.object(sync.city, "collect", side_effect=TimeoutError()), \
                patch.object(sync.jobs, "collect", return_value=([item("second", title="招聘")], [])), \
                patch.object(sync.gov, "collect", return_value=([], [])), \
                patch.object(sync.library_feed, "collect", return_value=([], [])), \
                patch.object(sync.sources, "collect", return_value=([], [])):
            stats = sync.refresh("wuhan", root=self.root, now=NOW)
        self.assertEqual(stats["accepted"], 1)
        self.assertIn("TimeoutError", stats["sources"][0])

    def test_changes_during_fetch_are_not_overwritten(self):
        def delayed(*_):
            self.file.write_bytes(b"other edit")
            return [item(price=5)], set(), {}, []
        with patch.object(sync, "gather", side_effect=delayed), self.assertRaises(ValueError):
            sync.refresh("wuhan", root=self.root, now=NOW)
        self.assertEqual(self.file.read_bytes(), b"other edit")
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])

    def test_offline_check_and_no_result_status(self):
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()), patch.object(update, "refresh") as refresh:
            self.assertEqual(update.main(["--check"]), 0)
            refresh.assert_not_called()
            refresh.return_value = {"accepted": 0}
            self.assertEqual(update.main(["--dry-run"]), 2)
            refresh.side_effect = ValueError("invalid")
            self.assertEqual(update.main(["--dry-run"]), 1)
