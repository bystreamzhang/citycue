import json
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import catalog
import desk
import ops


class DailyPackets(TestCase):
    def setUp(self):
        folder=TemporaryDirectory(dir=".")
        self.addCleanup(folder.cleanup)
        self.base=Path(folder.name)
        self.root=self.base/"content"
        self.now=datetime(2026,12,22,8,tzinfo=catalog.CHINA)
        p=patch.object(ops,"RUNS",self.base/"history")
        p.start(); self.addCleanup(p.stop)
        for slug in ["wuhan","fuzhou"]:
            c=dict(id=slug,name=slug,updated="2026-12-20",hosts=["example.org"],events=[
                dict(id="art",title="示例",place="训练馆",start="2026-12-24",source="测试",
                     url="https://example.org/news",kind="展览",checked="2026-12-20",tags=["艺术"])])
            folder=self.root/slug
            folder.mkdir(parents=True)
            (folder/"city.json").write_text(json.dumps(c),encoding="utf8")
        self.body={"base":desk.queue(self.root,self.now)["base"],"cities":{"wuhan":{},"fuzhou":{}}}
        self.path=self.base/"daily-check.json"

    def send(self):
        self.path.write_text(json.dumps(self.body),encoding="utf8")
        return desk.process(self.path,self.root,self.now)

    def test_new_recheck_withdraw_and_no_double_count(self):
        day="2026-12-22"
        self.body["started_at"]="2026-12-22T07:59:55+08:00"
        self.body["cities"]["wuhan"]={"edit":{"art":{"checked":day}}}
        self.body["cities"]["fuzhou"]={"remove":{"art":"https://example.org/cancel"},"new":[
            dict(id="music",title="现场",place="音乐厅",source="示例",kind="演出",url="https://example.org/new",
                 start="2026-12-29",tags=["音乐"],checked=day)]}
        run=self.send()
        self.assertEqual(run["duration_s"],5)
        self.assertEqual([run["totals"][k] for k in ops.FIELDS],[1,0,1,1])
        self.assertIsNone(self.send())
        self.assertEqual(len(ops.load_runs()),1)

    def test_second_city_invalid_aborts_both(self):
        before=catalog.load(self.root)
        fields={"checked":"2026-12-22","price":0}
        self.body["cities"]["fuzhou"]={"edit":{"art":fields}}
        self.body["cities"]["wuhan"]={"edit":{"art":dict(fields,geo={"lat":0})}}
        self.assertEqual(self.send()["failure"],"validation")
        self.assertEqual(catalog.load(self.root),before)

    def test_reject_stale(self):
        self.body["base"]="old"
        self.assertEqual(self.send()["status"],"failed")

    def test_unchanged_uses_nulls(self):
        row=self.send()
        self.assertEqual(row["status"],"unchanged")
        for k in ["total_tokens","estimated_usd","duration_s"]:self.assertIsNone(row[k])

    def test_failed_source(self):
        del self.body["cities"]
        self.body["failure"]="source"
        self.assertEqual(self.send()["failure"],"source")

    def test_invalid_sources(self):
        e=catalog.load(self.root)["cities"][0]["events"][0]
        for extra in [{"reviews":[dict(url="https://example.org/x",period="today",summary="x",platform="x",date="2020-01-01")]},
                      {"poster":{"url":"http://example.org/x","source":e["url"],"credit":"x"}},
                      {"geo":dict(lat=91,lon=77,precision="venue",label="x",source=e["url"])}]:
            with self.assertRaises(ValueError):
                catalog.event(dict(e,**extra),["example.org"],"2026-12-22")

    def test_reject_cross_city_and_preserve_missing_price(self):
        file=self.root/"wuhan"/"city.json"
        self.assertIsNone(catalog.load(self.root)["cities"][0]["events"][0]["price"])
        city=json.loads(file.read_bytes())
        city["events"][0]["geo"]={"lat":26.1,"lon":119.3,"precision":"area","source":"https://example.org","label":"x"}
        with self.assertRaises(ValueError):
            catalog.validate(city,"wuhan")

    def test_priority_rotates_categories_and_ignores_online_map_gaps(self):
        from collections import Counter
        file=self.root/"wuhan"/"city.json"
        city=json.loads(file.read_bytes())
        example=city["events"][0]
        city["events"]=[dict(example,id=f"e-{i}",title=f"活动{i}",kind=kind,
                             place="活动线上报名",deadline=True)
                        for i,kind in enumerate(["招聘","招聘","招聘","演出","演出","市集"])]
        file.write_text(json.dumps(city),encoding="utf8")
        todo=desk.queue(self.root,self.now,3)["cities"]["wuhan"]["todo"]
        kinds={e["id"]:e["kind"] for e in city["events"]}
        self.assertEqual(len(Counter(kinds[row[0]] for row in todo)),3)
        self.assertTrue(all("geo" not in row[-1] for row in todo))

    def test_budget_goes_to_upcoming_events_before_closed_or_long_running_rows(self):
        file=self.root/"wuhan"/"city.json"
        city=json.loads(file.read_bytes())
        item=city["events"][0]
        city["events"]=[dict(item,id=f"route-{n}",title=f"老路线{n}",start="2026-12-01",permanent=True)
                        for n in range(68)]
        city["events"].extend([item,dict(item,id="closed",start="2026-12-01",end="2026-12-22",closed=[1])])
        file.write_text(json.dumps(city),encoding="utf8")
        entry=desk.queue(self.root,self.now,100)["cities"]["wuhan"]
        self.assertEqual(len(entry["known"]),65)
        self.assertEqual(entry["known"][0][0],"art")
        self.assertEqual(entry["omitted"],4)
        self.assertEqual(entry["mix"]["programs"],1)
        self.assertEqual(len(entry["discover"]),3)
        self.assertNotIn("closed",[row[0] for row in entry["todo"]])

    def test_new_mix_validates_with_legacy_history(self):
        self.body["cities"]["fuzhou"]={"new":[dict(id="open",title="公开讲座",kind="讲座",price=0,
            place="图书馆",start="2026-12-26",checked="2026-12-22",source="示例",url="https://example.org/x",tags=[])]}
        row=self.send()
        mix=row["mix"]["fuzhou"]
        self.assertEqual(mix["after"]["programs"]-mix["before"]["programs"],1)
        self.assertEqual(mix["after"]["free"],1)
        ops.validate({k:v for k,v in row.items() if k!="mix"})
        mix["after"]["topics"]["阅读讲座"]=100
        with self.assertRaises(ValueError):
            ops.validate(row)

    def test_document_comparison_never_counts_as_usage(self):
        from ops import brief
        folder=self.base/"ops"
        folder.mkdir()
        (folder/"queue.json").write_text(json.dumps({"base":self.body["base"]}),encoding="utf8")
        (folder/"EDITOR.txt").write_text("核实",encoding="utf8")
        with patch.object(brief,"count",return_value=[14,211]):
            row=self.send()
        self.assertIsNone(row["total_tokens"])
        self.assertIsNone(row["estimated_usd"])
        self.assertEqual(row["context"]["brief_tokens"],14)
        self.assertEqual(ops.load_runs()[0]["context"]["full_tokens"],211)
        self.assertIsNone(brief.compare(folder,"wrong-base","{}"))
        with patch.object(brief,"count",return_value=None):
            result=brief.compare(folder,self.body["base"],"{}")
        self.assertIsNone(result["brief_tokens"])
        self.assertIsNone(result["encoding"])
        row["context"]["full_tokens"]=-1
        with self.assertRaises(ValueError):
            ops.validate(row)
