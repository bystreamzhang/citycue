"""Use isolated synthetic content and telemetry. Never modify real metrics."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import catalog
import ops
from ops.__main__ import main


STAMP = "2025-01-10T16:00:00+08:00"


def event(ident, **extra):
    return dict(dict(id=ident, title=ident, kind="展览", place="测试馆", tags=["艺术", "室内"],
                     start="2025-01-10", checked="2025-01-10", source="测试站",
                     url="https://example.org/"+ident), **extra)


def city(*rows, slug="a"):
    return dict(id=slug, name="测试城", updated="2025-01-10", hosts=["example.org"],
                events=list(rows))


def put(root, content):
    file = root/content["id"]/"city.json"
    file.parent.mkdir(exist_ok=True, parents=True)
    file.write_text(json.dumps(content), encoding="utf-8")


class Metrics(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for key, value in {"RUNS": self.root/"runs", "PENDING": self.root/"pending"}.items():
            swap = patch.object(ops, key, value)
            swap.start()
            self.addCleanup(swap.stop)
        self.before = self.root/"old"
        self.after = self.root/"new"
        put(self.before, city(event("foo")))
        put(self.after, city(event("foo"), event("bar")))

    def test_actual_change_and_recheck(self):
        before = city(event("a", checked="2025-01-09"), event("b"), event("c"), event("d"))
        after = city(event("a"), event("b", place="换场"), event("d", tags=["室内","艺术"]), event("e"))
        _, totals = ops.measure([before], [after], STAMP)
        for key in ops.FIELDS:
            self.assertEqual(totals[key], 1, key)

    def test_active_denominator_and_source_deduplication(self):
        a = city(event("a", price=0, geo={"precision": "area"}),
                 event("b", start="2025-01-10T13:00", poster={"url": "test"}),
                 event("c", checked="2025-01-03", start="2025-01-24", reviews=[{}]),
                 event("d", checked="2025-01-04", start="2025-01-23", poster={"url": "test"}))
        b = city(event("a", kind="户外", start="2024-12-31", permanent=True), slug="b")
        by_city, totals = ops.measure([], [a,b], STAMP)
        self.assertEqual(totals["events"], 5)
        self.assertEqual(by_city["a"]["active"], 3)
        self.assertEqual(totals["active"], 4)
        self.assertEqual(totals["upcoming_14d"], 3)
        self.assertEqual(totals["fresh_7d"], 3)
        for key in ("hosts","geo","poster","reviews","priced"):
            self.assertEqual(totals[key], 1)
        self.assertEqual(totals["kinds"], 2)

    def test_offset_and_unknown_cost(self):
        row = ops.record_run(self.before, self.after, "day-one", started_at="2025-01-10T07:59:58Z",
                             finished_at=STAMP)
        self.assertEqual(row["duration_s"], 2)
        self.assertEqual(row["status"], "success")
        self.assertIsNone(row["estimated_usd"])
        self.assertIsNone(row["total_tokens"])
        self.assertEqual(ops.load_runs(), [row])

    def test_idempotent_read_and_no_overwrite(self):
        first = ops.record_run(self.before, self.before, "manual", finished_at=STAMP)
        self.assertEqual(first["status"], "unchanged")
        with self.assertRaises(FileExistsError):
            ops.record_run(self.before, self.after, "manual")
        second = ops.record_run(self.before, None, "b", status="failed", failure="timeout",
                                finished_at="2025-01-10T18:30:00+08:00")
        self.assertEqual(ops.load_runs(1), [second])
        self.assertEqual(ops.load_runs(), [second, first])
        self.assertEqual(second["totals"]["added"], 0)

    def test_invalid_catalog_records_failure(self):
        put(self.after, city(event("foo", url="file:///private")))
        with self.assertRaises(ValueError):
            ops.record_run(self.before, self.after, "bad-input")
        row, = ops.load_runs()
        self.assertEqual(row["failure"], "validation")
        self.assertEqual(row["totals"]["events"], 1)

    def test_closed_public_schema(self):
        row = ops.backfill("batch", before=self.before)
        self.assertIsNone(row["duration_s"])
        for extra in ({"prompt":"private"}, {"total_tokens":-2},
                      {"model":"sk-should-not-export"}, {"estimated_usd":1}):
            with self.assertRaises(ValueError):
                ops.validate({**row, **extra})
        for bad in ("../escape", "x/y", "", "a"*81):
            with self.assertRaises(ValueError):
                ops.begin(bad, before=self.before)

    def test_cli_and_failure_cleanup(self):
        with redirect_stdout(StringIO()):
            self.assertEqual(main(["begin","--id","daily","--before",str(self.before)]), 0)
            self.assertEqual(main(["finish","--id","daily","--failed","source"]), 0)
        row, = ops.load_runs()
        self.assertFalse(list(ops.PENDING.glob("*.json")))
        self.assertEqual(row["failure"], "source")
        self.assertEqual(row["status"], "failed")

    def test_cached_cost_not_double_counted(self):
        unit = {"input":1, "cached":0.1, "output":4}
        data = dict(input_tokens=1000, cached_tokens=200, output_tokens=400,
                    rate_per_million=unit)
        calc = ops.usage_info(data)
        self.assertEqual(calc["total_tokens"], 1400)
        self.assertEqual(calc["estimated_usd"], 0.00242)
        del data["cached_tokens"]
        self.assertIsNone(ops.usage_info(data)["estimated_usd"])
        with self.assertRaises(ValueError):
            ops.usage_info({**data,"cached_tokens":1001})
        with self.assertRaises(ValueError):
            ops.usage_info({**data,"total_tokens":123})
        with self.assertRaises(ValueError):
            ops.usage_info({**data,"prompt":"do not publish"})

    def test_private_codex_trace(self):
        path = self.root/"local.jsonl"
        row = dict(type="turn.completed", usage={"input_tokens":124,"cached_input_tokens":12,
                                                "output_tokens":33,"reasoning_output_tokens":8})
        content = [dict(type="item.completed",text="PRIVATE_DATA"),row,row]
        path.write_text("\n".join(map(json.dumps, content)), encoding="utf8")
        usage = ops.read_codex_usage(path)
        self.assertEqual(usage["total_tokens"], 314)
        self.assertEqual(usage["cached_tokens"], 24)
        ops.record_run(self.before, self.after, "local", usage=usage)
        self.assertNotIn("PRIVATE_DATA", json.dumps(ops.load_runs()))
        for events in ([row,dict(type="turn.failed")], [dict(type="turn.started")], []):
            path.write_text("\n".join(map(json.dumps, events)), encoding="utf8")
            self.assertIsNone(ops.read_codex_usage(path)["total_tokens"])

    def test_git_backfill_rejects_options(self):
        with self.assertRaises(ValueError):
            ops.backfill("ci", base="--help")
        self.assertEqual(ops._git_cities("0"*40), [])
