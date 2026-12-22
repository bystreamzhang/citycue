from datetime import datetime, timedelta
from unittest import TestCase

import catalog
import ops
from ops import diversity as d


NOW = datetime(2026, 12, 22, 12, tzinfo=catalog.CHINA)


def item(name, **extra):
    return dict({"id": name, "kind": "演出", "title": name, "tags": [], "place": "剧院",
                 "start": "2026-12-26", "url": "https://example.org/news"}, **extra)


class ProgramMix(TestCase):
    def test_sessions_are_preserved_but_same_show_counts_once(self):
        rows = [item("one", title="光与影 · 跨年夜", start="2026-12-31"),
                item("two", title="光与影 · 元旦午场", start="2027-01-01", price=39),
                item("other", title="光与影", place="公园", price=0),
                item("talk", kind="讲座"), item("game", kind="体育", tags=["运动"])]
        self.assertEqual(d.profile(rows, NOW), dict(programs=4, weekend=3, free=1, priced=2,
                         topics={"演出": 2, "阅读讲座": 1, "运动": 1}))

    def test_exclusions_and_window_edges(self):
        rows = [item("campus", tags=["校园"]), item("job", kind="招聘"),
                item("hust", kind="讲座", url="https://cm.hust.edu.cn/x"),
                item("walk", permanent=True), item("ddl", deadline=True),
                item("end", start="2026-12-22T10:00", end="2026-12-22T12:00"),
                item("closed", start="2026-12-20", end="2026-12-22", closed=[1]),
                item("daily", start="2026-12-21T09:00", end="2026-12-22T10:00", daily=True),
                item("future", start="2027-01-05"), item("past", start="2026-12-21"),
                item("last", kind="休闲", tags=["放映"], start="2027-01-04")]
        self.assertEqual(d.profile(rows, NOW), dict(programs=1, weekend=0, free=0, priced=0,
                         topics={"电影": 1}))
        inactive = {x["id"] for x in rows if not ops._live(x, NOW.isoformat())}
        self.assertEqual(inactive, {"end", "closed", "daily", "past"})

    def test_empty_beats_and_rotating_discovery(self):
        mix = d.profile([item("one")], NOW)
        days = [d.explore(mix, NOW.date()+timedelta(days=i)) for i in range(len(d.TOPICS))]
        self.assertTrue(all(len(set(row)) == 3 and "演出" not in row[:2] for row in days))
        self.assertEqual(set().union(*days), set(d.TOPICS))

    def test_closed_schema_and_unknown_prices(self):
        mix = d.profile([item("talk", kind="活动", tags=["阅读"], price=None)], NOW)
        self.assertTrue(d.valid(mix, 1))
        self.assertFalse(d.valid(dict(mix, free=1), 1))
        self.assertFalse(d.valid(dict(mix, topics={"unexpected": 1}), 1))
        self.assertFalse(d.valid(dict(mix, topics={"休闲": True}), 1))
        self.assertFalse(d.valid(dict(mix, extra=3), 1))
