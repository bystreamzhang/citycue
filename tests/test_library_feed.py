"""省图影视预告的离线回归测试。"""

from datetime import datetime
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from catalog import library_feed as feed


NOW = datetime.fromisoformat("2026-12-22T12:00:00+08:00")


def section(name="恶意", date="2026年12月23日（周三）14:30", synopsis="电影"):
    return (f"<div><h3>《{name}》</h3><p><span>时间：</span>{date}</p>"
            "<p>地址：省图书馆三楼影视观摩厅</p>"
            f"<p>简介：{synopsis}</p></div>")


class ParseLibrary(unittest.TestCase):
    def test_known_films_match_snapshot(self):
        body = (section("江湖喜事", "2026年12月27日（周日）14:30") + section()
                + section("狂野时代", "2026年12月30日（周三）14:30") + section())
        expected = [{"id": "art-library-202612" + day + "1430", "title": f"省图放映 · 《{name}》",
                     "price": 0, "url": feed.INDEX, "extra": "https://example.org/check", "checked": "2026-12-22"}
                    for day, name in (("23", "恶意"), ("27", "江湖喜事"), ("30", "狂野时代"))]
        self.assertEqual(len(expected), 3)
        self.assertEqual(feed.parse_list(body, NOW, known=expected), expected)
        for entry in expected:
            self.assertEqual(entry["price"], 0)
            self.assertTrue(entry["extra"])

    def test_do_not_transfer_admission_terms(self):
        for body in (section("新片"), section(date="2026年12月23日 18:30"),
                     section(synopsis="本场须购票，票价待定")):
            with self.subTest(body=body):
                known = [{"id": "art-library-202612231430", "title": "省图放映 · 《恶意》",
                          "url": feed.INDEX, "price": 0}]
                row, = feed.parse_list(body, NOW, known=known)
                self.assertIsNone(row["price"])
                self.assertNotIn("免费", row["tags"])
                self.assertNotIn("无需预约", row["note"])
                self.assertEqual(row["url"], feed.INDEX)
                if "电影" in body:
                    self.assertIn("电影", row["tags"])

    def test_music_not_film(self):
        body = section("黄河大合唱", "2026年12月24日（周四）&nbsp;9：30", "经典音乐专辑")
        row, = feed.parse_list(body, NOW)
        self.assertEqual(row["start"], "2026-12-24T09:30")
        self.assertIn("音乐", row["tags"])
        self.assertNotIn("电影", row["tags"])
        self.assertIsNone(row["price"])

    def test_reject_invalid_ambiguous_and_hidden(self):
        for body in (
            section(date="2026年12月32日 14:30"),
            section(date="2026年12月23日（星期二）14:30"),
            section(date="2026年12月21日 14:30"),
            section(date="12月23日14:30"),
            section(date="2026年12月23日 14:30-16:30"),
            section().replace("三楼", "四楼"),
            section("取消放映"),
            section(synopsis="本场活动延期"),
            section("联系 example@example.com"),
            section() + section("冲突影片") + section(),
            "<script>" + section() + "</script>",
            "<h3>无时间</h3><h3>无地点</h3><p>时间：2026年12月23日14:30</p>",
        ):
            with self.subTest(body=body):
                self.assertEqual(feed.parse_list(body, NOW), [])
        started = datetime.fromisoformat("2026-12-23T06:30:00+00:00")
        self.assertEqual(feed.parse_list(section(), started), [])

    def test_fixed_sources_and_size_limit(self):
        for url in (feed.INDEX + "detail", feed.INDEX.replace("https", "http"),
                    feed.INDEX.replace(".cn/", ".cn.example/")):
            with self.assertRaises(ValueError):
                feed._read(url)
        self.assertIsNone(feed._NoRedirect().redirect_request(None, None, 302, "", {}, feed.INDEX))
        with patch.object(feed, "build_opener") as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b"x" * (feed.LIMIT + 1)
            with self.assertRaises(ValueError):
                feed._read(feed.INDEX)
            response.read.assert_called_once_with(feed.LIMIT + 1)


@patch.object(feed.time, "sleep")
class CollectLibrary(unittest.TestCase):
    def test_limited_access(self, sleep):
        pages = {feed.ROBOTS: "User-agent: *\nCrawl-delay: 2\nAllow: /",
                 feed.INDEX: section() + '<a href="https://example.org">详情</a>'}
        with patch.object(feed, "_read", side_effect=pages.__getitem__) as read:
            rows, logs = feed.collect(NOW)
        self.assertEqual(read.call_count, 2)
        sleep.assert_called_once_with(2)
        self.assertEqual(rows[0]["id"], "art-library-202612231430")
        self.assertIn("收录 1", logs[0])

    def test_fail_closed(self, sleep):
        for rule in ("User-agent: *\nDisallow: /hd/", "User-agent: *\nCrawl-delay: 15",
                     "<html>出错</html>", TimeoutError(), HTTPError(feed.ROBOTS, 403, "", {}, None)):
            with self.subTest(rule=rule), patch.object(feed, "_read", side_effect=[rule]) as read:
                events, logs = feed.collect(NOW)
                self.assertEqual(events, [])
                self.assertRegex(logs[0], "失败|跳过")
                read.assert_called_once_with(feed.ROBOTS)
        sleep.assert_not_called()

    def test_missing_robots_unrecognized_page(self, sleep):
        error = HTTPError(feed.ROBOTS, 404, "", {}, None)
        with patch.object(feed, "_read", side_effect=[error, "<p>暂无数据</p>"]):
            events, logs = feed.collect(NOW)
        self.assertEqual(events, [])
        self.assertIn("未识别", logs[0])
