"""Short offline fixtures model the two Wuhan approval table layouts."""
from datetime import datetime
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from catalog import gov


NOW = datetime.fromisoformat("2026-12-22T14:00:00+08:00")
EAST = gov.EAST + "202611/t20261110_2877312.shtml"
WEST = gov.WEST + "202612/t20261211_2892898.shtml"


def table(*rows):
    return "<table>" + "".join(
        "<tr>" + "".join(f"<td><p>{cell}</p></td>" for cell in row) + "</tr>" for row in rows) + "</table>"


EAST_HEAD = ["行政许可决定文书号", "举办单位", "演出名称", "演出场所", "演出时间", "演出场次", "批准时间", "许可机关", "备注"]
EAST_ROW = ["4201185120260002 55", "示例机构", "幸运26", "湖北省武汉市东湖新技术开发区光谷步行街（沃克斯酒吧主舞台）",
            "2026/12/26", "1场", "2026/10/27", "审批局", ""]
WEST_HEAD = ["演出名称", "举办单位", "演出时间", "演出地点", "行政许可决定文书号", "许可时间"]
WEST_ROW = ["壹贰叁 岁末暖歌蓝调民谣音乐会", "示例机构", "2027/1/23 19：30-21：00，共1场；",
            "湖北省武汉市硚口区解放大道632号武汉K11购物艺术中心L6层L601号", "420104512026000105", "2026/12/10"]


class GovParser(unittest.TestCase):
    def test_east_bare_date(self):
        row, = gov.parse_detail(EAST, table(EAST_HEAD, EAST_ROW), NOW)
        self.assertEqual(row["id"], "wh-420118512026000255")
        self.assertEqual(row["start"], "2026-12-26")
        self.assertEqual(row["end"], "")
        self.assertIsNone(row["price"])
        self.assertIn("光谷", row["tags"])
        self.assertIn("主舞台", row["place"])
        self.assertIn("获批", row["warning"])

    def test_west_timed(self):
        row, = gov.parse_detail(WEST, table(WEST_HEAD, WEST_ROW), NOW)
        self.assertEqual(row["id"], "wh-420104512026000105")
        self.assertEqual(row["district"], "硚口区")
        self.assertEqual(row["start"], "2027-01-23T19:30")
        self.assertEqual(row["end"], "2027-01-23T21:00")
        self.assertIn("民谣", row["tags"])

    def test_two_shows_and_rollover(self):
        row = WEST_ROW.copy()
        row[2] = "2026/12/31 20：00-21：30、22：30-00：10，共2场；"
        html = table(WEST_HEAD, row)
        first, second = gov.parse_detail(WEST, html, NOW)
        self.assertEqual(first["end"], "2026-12-31T21:30")
        self.assertEqual(second["end"], "2027-01-01T00:10")
        after = datetime.fromisoformat("2026-12-31T21:50+08:00")
        self.assertEqual(gov.parse_detail(WEST, html, after), [dict(second, checked="2026-12-31")])

    def test_nonconsecutive_sessions(self):
        row = WEST_ROW.copy()
        row[2] = "2027/01/09 19：00-21：30<br>2027/01/16 14：00-16：00, 共2场；"
        items = gov.parse_detail(WEST, table(WEST_HEAD, row), NOW)
        self.assertEqual([i["start"] for i in items], ["2027-01-09T19:00", "2027-01-16T14:00"])

    def test_exclude_ambiguous_dates_and_past(self):
        for schedule in ["2026/12/01", "12月27日", "2027/2/30", "2026/12/27至2027/1/6",
                         "2026/12/27 18:00-16:00", "2026/12/27 14:00-16:00 另行通知"]:
            row = EAST_ROW.copy()
            row[4] = schedule
            with self.subTest(schedule=schedule):
                self.assertFalse(gov.parse_detail(EAST, table(EAST_HEAD, row), NOW))

    def test_withdrawal_by_note_or_paragraph(self):
        cancelled = EAST_ROW.copy()
        cancelled[-1] = "本次演出已撤销"
        for extra in (table(EAST_HEAD, cancelled), "<p>许可文书 420118512026000255 已注销。</p>"):
            revoked = set()
            self.assertFalse(gov.parse_detail(EAST, table(EAST_HEAD, EAST_ROW) + extra, NOW, revoked))
            self.assertEqual(revoked, {"wh-420118512026000255"})

    def test_links_only_from_same_government_channel(self):
        href = EAST[len(gov.EAST):]
        html = f"""<a href="./{href}">营业性演出审批公示</a>
        <a href="{EAST}">营业性演出审批公示</a>
        <a href="{WEST}">营业性演出审批公示</a>
        <a href="{EAST}?test">营业性演出审批公示</a>
        <a href="//example.test/{href}">营业性演出审批公示</a>"""
        self.assertEqual([u for u, _ in gov._links(gov.EAST, gov._Page(html))], [EAST])
        self.assertIsNone(gov._NoRedirect().redirect_request(None, None, 302, "", {}, EAST))
        for url in (WEST, EAST.replace("https", "http"), EAST + "?test", EAST + "#frag"):
            with self.assertRaises(ValueError):
                gov._fetch(gov.EAST, url)


@patch.object(gov.time, "sleep")
class GovCollection(unittest.TestCase):
    def test_two_sites_and_one_failed_source(self, sleep):
        pages = {gov.EAST: f'<a href="{EAST}">营业性演出审批公示</a>', EAST: table(EAST_HEAD, EAST_ROW)}

        def read(index, url):
            if index == gov.WEST:
                raise TimeoutError()
            if url.endswith("robots.txt"):
                raise HTTPError(url, 404, "missing", {}, None)
            return pages[url]

        with patch.object(gov, "_fetch", side_effect=read):
            rows, logs = gov.collect(NOW)
        self.assertEqual(len(rows), 1)
        self.assertIn("采集失败", logs[1])
        self.assertTrue(sleep.called)

    def test_robots_deny(self, sleep):
        with patch.object(gov, "_fetch", return_value="User-agent: *\nDisallow: /") as fetch:
            rows, logs = gov.collect(NOW)
        self.assertEqual(fetch.call_count, 2)
        self.assertFalse(rows)
        self.assertTrue(all("跳过" in line for line in logs))

    def test_cross_page_cancellation(self, sleep):
        cancel = gov.EAST + "202612/t20261221_2900654.shtml"
        pages = {gov._robots_url(gov.EAST): "User-agent: *\nCrawl-delay: 2",
                 gov._robots_url(gov.WEST): "User-agent: *\nDisallow: /",
                 gov.EAST: (f'<a href="{EAST}">营业性演出审批公示</a>'
                            f'<a href="{cancel}">关于撤销营业性演出许可的公示</a>'),
                 EAST: table(EAST_HEAD, EAST_ROW), cancel: "<p>许可编号 420118512026000255</p>"}
        withdrawn = set()
        with patch.object(gov, "_fetch", side_effect=lambda index, url: pages[url]):
            rows, logs = gov.collect(NOW, withdrawn)
        self.assertEqual(rows, [])
        self.assertEqual(withdrawn, {"wh-420118512026000255"})
        self.assertIn("撤销或暂停 1", logs[0])
        sleep.assert_called_with(2)
