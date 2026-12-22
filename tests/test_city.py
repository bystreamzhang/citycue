"""Synthetic cards follow the public Wuhan list's visible field order."""
from datetime import datetime
from io import BytesIO
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from catalog import city

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=city.WUHAN)


def card(title="武汉双年展", when="2026.10.01-2027.05.30", number=200812,
         price="", place="武汉美术馆(汉口馆)", section="休闲展览"):
    return f"""<h2>{section}</h2><article>
    <h3>{title}</h3><div>推荐指数 <img src="star.png"></div>
    <a href="/xiuxian/2026921/{number}.shtm">查看攻略</a>
    <a href="https://example.com/">购票入口</a>
    <p><span>活动时间</span><span>{when}</span></p>
    <p>嘉宾阵容 <span>见原文</span></p>{price}
    <p>活动地址 <span>{place}</span></p>
    <p>活动亮点 可获免费小礼品，免费寄存。门票免费仅为干扰文本。</p></article>"""


def parse(fragment, url=city.HOME):
    return city.parse_listing(url, fragment, NOW)


class CityTests(unittest.TestCase):
    def test_range_active_and_price_unknown(self):
        r, = parse(card())
        self.assertEqual(r["id"], "bdb-200812")
        self.assertEqual(r["kind"], "展览")
        self.assertEqual(r["start"], "2026-10-01")
        self.assertEqual(r["end"], "2027-05-30")
        self.assertEqual(r["url"], city.HOME + "2026921/200812.shtm")
        self.assertIsNone(r["price"])
        self.assertFalse(r["from_price"])
        self.assertNotIn("免费", r["note"])
        self.assertIn("美术馆", r["tags"])

    def test_multiple_cards_and_tags(self):
        html = card() + card(number=200752, place="武汉美术馆(琴台馆)") + card(
            title="武汉动漫游戏节", number=202309, section="博览展会", place="洪山区展览中心")
        result = parse(html)
        self.assertEqual(len(result), 3)
        self.assertEqual(result[2]["district"], "洪山区")
        self.assertIn("漫展", result[2]["tags"])

    def test_discrete_dates(self):
        html = card("跨年演唱会", "2026.12.31 2026.12.31 2027.01.02",
                    number=987, section="演唱会")
        a, b = parse(html)
        self.assertEqual([a["id"], b["id"]], ["bdb-987-20261231", "bdb-987-20270102"])
        self.assertEqual(a["end"], "")
        self.assertEqual(b["kind"], "演出")
        self.assertEqual(b["start"], "2027-01-02")

    def test_skip_open_incomplete_and_past_dates(self):
        for when in ("2026.06.10起", "2026.12.21", "2027.02.30", "12.26",
                     "2026.01.01-2026.12.21", "2027.01.02-2027.01.01", "常年"):
            with self.subTest(when=when):
                self.assertEqual(parse(card(when=when)), [])
        self.assertEqual(len(parse(card(when="2026.10.01-2026.12.22"))), 1)

    def test_remove_redundant_concert_range_only_when_all_days_present(self):
        run = card("巡回演唱会", "2027.04.09-2027.04.11", number=11,
                   section="演唱会", place="武汉体育中心")
        sessions = card("巡回演唱会", "2027.04.09 2027.04.10 2027.04.11",
                        number=12, section="演唱会", place="武汉体育中心主体育场")
        result = parse(run + sessions)
        self.assertEqual(len(result), 3)
        self.assertTrue(all(not e["end"] for e in result))
        self.assertEqual(len(parse(run + sessions.replace(" 2027.04.10", ""))), 3)
        self.assertEqual(len(parse(run + sessions.replace("武汉体育中心", "其他场馆"))), 4)

    def test_timed_session(self):
        e, = parse(card(when="2026.12.22 11:00-14:00"))
        self.assertEqual(e["start"], "2026-12-22T11:00")
        self.assertEqual(e["end"], "2026-12-22T14:00")
        self.assertEqual(parse(card(when="2026.12.22 09:00-10:00")), [])

    def test_price_fields(self):
        for label, numeric, minimum in [("免费", 0, False), ("98元起", 98, True),
                ("￥25.5", 25.5, False), ("120元至380元", 120, True),
                ("免费领礼品", None, False), ("0元至120元", None, False)]:
            with self.subTest(label=label):
                e, = parse(card(price=f"<p>活动票价：<span>{label}</span></p>"))
                self.assertEqual(e["price"], numeric)
                self.assertEqual(e["from_price"], minimum)
                if minimum:
                    self.assertIn("起价", e["note"])

    def test_various_sections(self):
        for title, expected in [
            ("武汉夜市", "市集"), ("儿童剧", "亲子"), ("东湖骑行", "户外"),
            ("脱口秀", "演出"), ("国风游园", "休闲"), ("摄影展", "展览")]:
            with self.subTest(title=title):
                event, = parse(card(title, section="近期活动"))
                self.assertEqual(event["kind"], expected)

    def test_price_split_across_elements(self):
        e, = parse(card(price="<p>活动门票 <b>99</b><span>元</span><em>起</em></p>"))
        self.assertEqual(e["price"], 99)
        self.assertTrue(e["from_price"])

    def test_only_local_article_links(self):
        outside = "https://example.com/xiuxian/"
        self.assertEqual(parse(card(), outside), [])
        self.assertEqual(parse(card().replace("/xiuxian/", outside)), [])
        self.assertEqual(parse("<script>" + card() + "</script>"), [])
        with self.assertRaises(ValueError):
            city._get(outside)

    @patch("catalog.city.time.sleep")
    @patch("catalog.city._get")
    def test_robots_refusal(self, fetch, sleep):
        fetch.return_value = "User-agent: *\nDisallow: /xiuxian/"
        events, state = city.collect(NOW)
        self.assertEqual(events, [])
        self.assertIn("访问受限", state[0])
        sleep.assert_not_called()
        fetch.assert_called_once_with(city.ROBOTS)

    @patch("catalog.city.time.sleep")
    @patch("catalog.city._get")
    def test_stop_rate_limit_and_keep_partial_results(self, fetch, sleep):
        error = HTTPError(city.HOME, 429, "", {}, BytesIO())
        fetch.side_effect = ["", card(), card(), error]
        events, state = city.collect(NOW)
        self.assertTrue(error.closed)
        self.assertEqual(len(events), 1)
        self.assertEqual(fetch.call_count, 4)
        self.assertIn("访问受限", state[0])
        self.assertIn("读取失败", state[0])

    @patch("catalog.city._get", side_effect=OSError("offline"))
    def test_network_failure(self, fetch):
        events, state = city.collect(NOW)
        self.assertEqual(events, [])
        self.assertIn("失败", state[0])
