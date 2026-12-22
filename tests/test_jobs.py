"""离线样例。仅保留测试所需的标签、日期与地点。"""

from datetime import datetime
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from catalog import jobs


NOW = datetime.fromisoformat("2026-12-22T12:00+08:00")
FAIR = jobs.BASE + "/zjob/2470682.htm"
TALK = jobs.BASE + "/extxjh/651796087768050.do"
LIST = """<li><a href="/zjob/2470682.htm">双选会</a></li>
<a href="/zjob/2470682.htm">重复</a>
<a href="https://other.example/zjob/234.htm">外链</a>
<a href="/extxjh/651796087768050.do">宣讲会</a>"""
FAIR_BODY = """<h4>2027届本科毕业生考研后专场双选会</h4>
<div><span>举办时间：</span> 2026-12-26 14:00 &nbsp; 举办地点：大学生活动中心一楼广场</div>
<p>会议时间：2026年12月26日（周六）14:00-18:00</p>
<p>会议地点：华中科技大学大学生活动中心4楼展厅</p>
<p>咨询 test@example.com</p>"""
TALK_BODY = """<script>开始时间：2000-01-01 00:00</script>
<h4>方田教育校园招聘</h4>
<div>开始时间：2026-12-23 14:30 结束时间：2026-12-23 17:30 举办地点：大学生活动中心B座303</div>"""


class ParseJobs(unittest.TestCase):
    def test_conflicting_locations(self):
        event, = jobs.parse_detail(FAIR, FAIR_BODY, NOW)
        self.assertEqual(event["id"], "job-2470682")
        self.assertEqual(event["start"], "2026-12-26T14:00")
        self.assertEqual(event["end"], "2026-12-26T18:00")
        self.assertIn("楼层待核实", event["place"])
        self.assertIn("4楼展厅", event["warning"])
        self.assertIn("一楼广场", event["warning"])
        self.assertNotIn("@", str(event))

    def test_equivalent_floor_and_month_day(self):
        html = FAIR_BODY.replace("一楼广场", "四楼展厅").replace("2026年12月26日（周六）", "12月26日周六 ")
        event, = jobs.parse_detail(FAIR, html, NOW)
        self.assertFalse(event["warning"])
        self.assertEqual(event["end"], "2026-12-26T18:00")

    def test_talk(self):
        event, = jobs.parse_detail(TALK, TALK_BODY, NOW)
        self.assertEqual(event["id"], "job-651796087768050")
        self.assertEqual(event["place"], "大学生活动中心B座303")
        self.assertEqual(event["title"], "方田教育校园招聘")
        self.assertEqual(event["end"], "2026-12-23T17:30")
        self.assertIn("宣讲会", event["tags"])
        self.assertFalse(event["deadline"])

    def test_invalid_date_and_past(self):
        for old, new in [("12-26", "12-41"), ("2026-12-26", "12月26日"),
                         ("2026年12月26", "2026年12月25"), ("2026-12-26", "2025-12-26"),
                         ("2027届", "取消 2027届")]:
            with self.subTest(new=new):
                self.assertEqual(jobs.parse_detail(FAIR, FAIR_BODY.replace(old, new), NOW), [])
        started = datetime.fromisoformat("2026-12-23T06:30+00:00")
        self.assertEqual(jobs.parse_detail(TALK, TALK_BODY, started), [])
        self.assertEqual(jobs.parse_detail(TALK, TALK_BODY + TALK_BODY, NOW), [])

    def test_restrict_source(self):
        for url in [FAIR.replace("https", "http"), FAIR + "?test", FAIR.replace(".cn/", ".cn.example/")]:
            self.assertEqual(jobs.parse_detail(url, FAIR_BODY, NOW), [])
            with self.assertRaises(ValueError):
                jobs._read(url)
        self.assertIsNone(jobs._NoRedirect().redirect_request(None, None, 302, "", {}, FAIR))


@patch.object(jobs.time, "sleep")
class CollectJobs(unittest.TestCase):
    def test_filter_and_deduplicate(self, sleep):
        pages = {jobs.ROBOTS: "User-agent: *\nDisallow: /extxjh/\nCrawl-delay: 2",
                 jobs.INDEX: LIST, FAIR: FAIR_BODY}
        with patch.object(jobs, "_read", side_effect=pages.__getitem__) as read:
            events, logs = jobs.collect(NOW)
            self.assertEqual(read.call_count, 3)
            self.assertEqual(len(events), 1)
            self.assertIn("受限", logs[0])
            sleep.assert_called_with(2)

    def test_missing_robots_and_partial_failure(self, sleep):
        err = HTTPError(jobs.ROBOTS, 404, "Not Found", {}, None)
        with patch.object(jobs, "_read", side_effect=[err, LIST, TimeoutError(), TALK_BODY]):
            events, logs = jobs.collect(NOW)
            self.assertTrue(err.closed)
            self.assertEqual([e["url"] for e in events], [TALK])
            self.assertIn("读取失败 1", logs[0])

    def test_no_false_success(self, sleep):
        for response in [TimeoutError(), "<html>error</html>", "User-agent: *\nDisallow: /"]:
            with self.subTest(response=response), patch.object(jobs, "_read", side_effect=[response]):
                events, logs = jobs.collect(NOW)
                self.assertFalse(events)
                self.assertRegex(logs[0], "失败|跳过")
        with patch.object(jobs, "_read", side_effect=["", "<h1>403</h1>"]):
            self.assertIn("未识别", jobs.collect(NOW)[1][0])
