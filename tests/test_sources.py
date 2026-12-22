"""Offline synthetic fragments matching the public notices' field structure."""
from datetime import datetime
import unittest
from unittest.mock import patch

from catalog import sources as src

NOW = datetime(2026, 12, 22, 11, tzinfo=src.WUHAN)
SSE = "https://sse.hust.edu.cn/info/1077/4818.htm"
FORUM = """<title>具身智能前沿论坛-软件学院</title>
<p>2026-12-21 点击</p><table>
<tr><td>讲座时间</td><td>2026-12-23 08:00:00</td></tr>
<tr><td>讲座位置</td><td>中国·武汉华中科技大学软件学院1002报告厅</td></tr></table>"""


class SourceTest(unittest.TestCase):
    def test_event_date_not_publication(self):
        record, = src.parse_detail(SSE, FORUM, NOW)
        self.assertEqual(record["id"], "sse-4818")
        self.assertEqual(record["start"], "2026-12-23T08:00")
        self.assertEqual(record["title"], "具身智能前沿论坛")
        self.assertIn("1002", record["place"])
        self.assertFalse(record["deadline"])
        self.assertEqual(src.parse_detail(SSE, FORUM, NOW.replace(day=23)), [])

    def test_missing_or_conflicting_evidence(self):
        for html in (FORUM.replace("12-23", "12-32"), FORUM.replace("讲座时间", "发布时间"),
                     FORUM.replace("武汉", "上海"), FORUM + FORUM,
                     "<title>讲座</title>发布时间：2026年12月22日 15:00<img src='poster.jpg'>"):
            self.assertEqual(src.parse_detail(SSE, html, NOW), [])

    def test_allowlist(self):
        for bad in (SSE+"?x=1", SSE.replace("https", "http"), SSE.replace("1077", "222"),
                    SSE.replace(".cn", ".cn.other.com"), SSE.replace("sse.", "sse.xyz@")):
            self.assertEqual(src.parse_detail(bad, FORUM, NOW), [])
            with self.assertRaises(ValueError):
                src._get(bad)

    def test_management_and_civil(self):
        for key, channel, time_field, place_field in [
            ("cm", "1696", "活动时间", "活动地址"),
            ("civil", "1376", "时 间", "地 点"),
            ("maths", "1293", "报告时间", "报告地点"),
        ]:
            html = (f"<title>示例报告</title><p>时间：2026-12-20</p><p>{time_field}："
                    f"2026年12月23日（周三）14:30-16:00</p><p>{place_field}：会议室</p>")
            r, = src.parse_detail(f"https://{key}.hust.edu.cn/info/{channel}/99.htm", html, NOW)
            self.assertEqual(r["start"], "2026-12-23T14:30")
            self.assertEqual(r["end"], "2026-12-23T16:00")
            self.assertEqual(r["place"], "会议室")

    def test_single_full_deadline(self):
        url = "https://eco.hust.edu.cn/info/1004/13573.htm"
        html = ("<title>实践赛通知</title><table><tr><td>提交作品时间</td></tr>"
                "<tr><td>2027年3月5日12:00前</td></tr></table>")
        record, = src.parse_detail(url, html, NOW)
        self.assertTrue(record["deadline"])
        self.assertEqual(record["start"], "2027-03-05T12:00")
        self.assertEqual(src.parse_detail(url, html+"报名2027年2月1日前", NOW), [])
        self.assertEqual(src.parse_detail(url, html.replace("2027年", ""), NOW), [])
        result, = src.parse_detail(url, html.replace("12:00", ""), NOW)
        self.assertEqual(result["start"], "2027-03-05")

    @patch("catalog.sources.time.sleep")
    @patch("catalog.sources._get")
    def test_robots_and_duplicates(self, fetch, sleep):
        fetch.return_value = "User-agent: *\nDisallow: /"
        self.assertEqual(src._crawl("sse", NOW)[0], [])
        self.assertEqual(fetch.call_count, 1)
        fetch.reset_mock()
        listing = ("<a href='../info/1077/4818.htm'>讲座</a>" * 2
                   + "<a href='https://example.com/info/1077/333.htm'>其他</a>")
        fetch.side_effect = ["", listing, FORUM]
        records, status = src._crawl("sse", NOW)
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual(records[0]["id"], "sse-4818")
        self.assertIn("跳过 0", status)

    @patch("catalog.sources._get", side_effect=OSError("offline"))
    def test_offline_status(self, fetch):
        events, states = src.collect(NOW)
        self.assertEqual(events, [])
        self.assertEqual(len(states), len(src.SITES))
        self.assertTrue(all("未能" in s for s in states))

    def test_notice_conflicts_and_private_contacts(self):
        for html in [FORUM + "<p>地点：西十二楼</p>", FORUM.replace("1002", "13800000000"),
                     FORUM.replace("08:00:00", "08:00-25:30"), FORUM + "<p>已取消</p>"]:
            self.assertEqual(src.parse_detail(SSE, html, NOW), [])
        online = FORUM.replace("1002报告厅", "腾讯会议号：123456789")
        event, = src.parse_detail(SSE, online, NOW)
        self.assertNotIn("123456789", str(event))

    @patch("catalog.sources.time.sleep")
    @patch("catalog.sources._get")
    def test_invalid_rules_stop_before_listing(self, fetch, sleep):
        fetch.return_value = "<html>verification failed</html>"
        self.assertEqual(src._crawl("sse", NOW)[0], [])
        self.assertEqual(fetch.call_count, 1)
        sleep.assert_not_called()

    @patch("catalog.sources.time.sleep")
    @patch("catalog.sources._get")
    def test_failures_and_limit_are_counted(self, fetch, sleep):
        listing = "".join(f"<a href='/info/1077/{number}.htm'>讲座</a>" for number in range(10, 16))
        fetch.side_effect = ["", listing, OSError(), FORUM, "", "", ""]
        records, status = src._crawl("sse", NOW)
        self.assertEqual(fetch.call_count, 7)
        self.assertEqual(len(records), 1)
        self.assertIn("跳过 3", status)
        self.assertIn("读取失败 1", status)
        self.assertIn("超出上限 1", status)
