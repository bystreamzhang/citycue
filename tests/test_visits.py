"""Test the read-only traffic collector without making network requests."""
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from ops import visits


class Traffic(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(dir=".")
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "traffic.json"
        self.when = datetime(2026, 12, 22, 15, 59, tzinfo=timezone.utc)
        self.opener = Mock()

    def capture(self, raw, offset=0):
        reply = io.BytesIO(raw)
        reply.status = 200
        self.opener.open.return_value = reply
        return visits.snapshot(self.path, self.when + timedelta(minutes=offset), self.opener)

    def test_get_once_per_beijing_day(self):
        sample = b'{"success":true,"data":{"page_pv":49,"page_uv":19,"site_pv":500,"id":"ignore"}}'
        self.assertEqual(self.capture(sample), "saved")
        self.assertEqual(self.capture(sample), "already recorded today")
        self.assertEqual(self.opener.open.call_count, 1)
        req = self.opener.open.call_args.args[0]
        self.assertEqual((req.method, req.full_url), ("GET", visits.API))
        self.assertEqual(req.get_header("X-bsz-referer"), visits.HOME)
        self.assertIsNone(req.data)
        self.assertIsNone(req.get_header("Authorization"))
        self.assertEqual(self.capture(sample, 1), "saved")
        self.assertEqual(visits.load(self.path), [
            {"at":"2026-12-22T23:59:00+08:00", "pv":49, "uv":19},
            {"at":"2026-12-23T00:00:00+08:00", "pv":49, "uv":19}])

    def test_bad_values_do_not_create_snapshot(self):
        for n in (None, False, "12", 1.4, -1, 2**53):
            with self.assertRaises(ValueError):
                visits.totals({"success":True, "data":{"page_uv":n, "page_pv":17}})
        for payload in (b'{"success":false}', b'{"success":true,"data":{"site_pv":9,"site_uv":5}}',
                        b'{"success":true,"data":{"page_pv":0,"page_uv":0}}', b'bad JSON', b'A'*4097):
            self.capture(payload)
            self.assertFalse(self.path.exists())

    def test_timeout_preserves_snapshot(self):
        self.capture(b'{"success":true,"data":{"page_pv":6,"page_uv":3}}')
        old = self.path.read_bytes()
        self.opener.open.side_effect = TimeoutError()
        self.assertIn("unavailable", self.capture(b"", 3))
        self.assertEqual(self.path.read_bytes(), old)
        self.assertIsNone(visits.NoRedirect().redirect_request(None, None, 302, "", {}, ""))

    def test_public_schema_and_order(self):
        record = {"at":"2026-12-22T23:59:00+08:00", "pv":3, "uv":2}
        for history in ([{**record, "id":"reject"}], [record, record], [{**record, "at":"2026-12-22"}]):
            self.path.write_text(json.dumps(history), encoding="utf8")
            with self.assertRaises(ValueError):
                visits.load(self.path)
