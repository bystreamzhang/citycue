"""Small, auditable packets between the editor and the static site.

CI processes an immutable inbox packet once. Never run publisher commands from
a data file. Rejected packets receive a failed receipt, not a catalog update.
"""
from datetime import datetime, timedelta
from pathlib import Path
from collections import Counter
from tempfile import TemporaryDirectory
import json
import hashlib
import shutil
import sys

import catalog
from catalog import update
import ops
from ops import brief, diversity

ROOT = Path(__file__).resolve().parent
REVIEW_SITES = {"www.bilibili.com","www.douyin.com","www.xiaohongshu.com","mp.weixin.qq.com",
                "www.douban.com","you.ctrip.com","www.dianping.com"}
MEDIA = ("geo","poster","reviews")
SEEDS = {
    "wuhan":["https://wh.bendibao.com/xiuxian/","https://www.library.hb.cn/hd/hdyg/ysyg/",
             "https://wlj.wuhan.gov.cn/","https://whsqyg.hbqyg.cn/","https://sse.hust.edu.cn/index/xshd.htm"],
    "fuzhou":["https://www.fjsen.com/zhuanti/node_320202.htm","https://wlt.fujian.gov.cn/zwgk/sjfb/ychdcx/",
              "https://wlj.fuzhou.gov.cn/","https://action.fjlib.net/action/web/publish.do?actionCmd=listSearch&offset=0",
              "https://tyj.fuzhou.gov.cn/zwgk/gzdt/","https://www.showstart.com/event/list?cityCode=0&siteId=11757487"]
}


def dump(data):
    return json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)


def fingerprint(payload):
    return hashlib.sha256(dump(payload).encode()).hexdigest()[:16]


def queue(root=None, at=None, limit=5):
    """Compact deltas. Rotate equal-priority items without sending full text."""
    now=at or datetime.now(catalog.CHINA)
    day=now.date()
    source=root or catalog.ROOT
    full=catalog.load(source)
    result={"base":fingerprint(full),"as_of":day.isoformat(),"cities":{}}
    for city in full["cities"]:
        slug=city["id"]
        active=[e for e in city["events"] if ops._live(e,now.isoformat())]
        def gaps(e):
            online = e.get("deadline") and any(x in e["place"] for x in ("线上", "邮件", "网络提交"))
            return [k for k in MEDIA if not e.get(k) and not (online and k == "geo")]

        # Pick different categories and source pages within each urgency band.
        topic = diversity.topic
        kinds, urls = Counter(), Counter()
        def priority(e):
            start=datetime.fromisoformat(e["start"]).date()
            age=(day-datetime.fromisoformat(e["checked"]).date()).days
            urgent=0 <= (start-day).days <= 2 and not e.get("permanent")
            return (-(age>=7),-int(urgent and age>=1),-min(age,30),kinds[topic(e)],
                    urls[e["url"]],-len(gaps(e)),
                    fingerprint([e["id"],day.isoformat()]))
        near=[e for e in active if e["start"][:10]<=(day+timedelta(days=13)).isoformat()]
        todo=[]
        pool=near.copy()
        for _ in range(min(limit,len(pool))):
            e=min(pool,key=priority)
            pool.remove(e)
            kinds[topic(e)]+=1
            urls[e["url"]]+=1
            todo.append([e["id"],e["title"],e["checked"],e["url"],gaps(e)])
        # Include imminent events before long-running notices and permanent routes.
        summary=diversity.profile(near,now)
        near.sort(key=lambda e:(bool(e.get("permanent")),e["start"][:10]<day.isoformat(),
                                e["start"],e["id"]))
        result["cities"][slug]={
            "sources":SEEDS.get(slug,[]),"next14":dict(Counter(e["kind"] for e in near)),
            "mix":summary,"discover":diversity.explore(summary,day),"omitted":max(0,len(near)-65),
            "todo":todo,"known":[[e["id"],e["start"][:10],e["title"][:36]] for e in near[:65]],
            "hosts":catalog.parse((source/slug/"city.json").read_bytes())["hosts"]}
    return result


def write_queue():
    text=dump(queue())+"\n"
    (ROOT/"ops"/"queue.json").write_text(text,encoding="utf8",newline="\n")
    print("Brief bytes:",len(text.encode()))


def require(value,reason):
    if not value:
        raise ValueError(reason)


def edit(city, changes, now):
    """Only seats in the existing schema can be modified. No new domains."""
    require(isinstance(changes,dict) and set(changes)<={"new","edit","remove"},"unknown city operation")
    old={e["id"]:e for e in city["events"]}
    new=changes.get("new",[])
    revise=changes.get("edit",{})
    remove=changes.get("remove",{})
    require(isinstance(new,list) and isinstance(revise,dict) and isinstance(remove,dict),"invalid delta")
    require(len(new)<=24 and len(revise)<=40 and len(remove)<=8,"split unusually large changes")
    require(not set(revise).intersection(remove),"conflicting updates")
    day=now.date().isoformat()
    additions=[]
    for e in new:
        require(isinstance(e,dict) and e.get("id") not in old and e.get("checked")==day, "invalid new event")
        require(e.get("permanent") or (e.get("end") or e.get("start",""))[:10]>=day,"already ended")
        additions.append(e)
    for eid,fields in revise.items():
        require(eid in old and isinstance(fields,dict) and "id" not in fields and fields.get("checked")==day,
                "unknown event or missing check date")
        e={**old[eid],**fields}
        for key in MEDIA:
            if fields.get(key,True) is None:
                e.pop(key,None)
        if e["place"]!=old[eid]["place"] and "geo" not in fields:
            e.pop("geo",None)
        if e["title"]!=old[eid]["title"] or e["place"]!=old[eid]["place"]:
            for key in ("poster","reviews"):
                if key not in fields:e.pop(key,None)
        additions.append(e)
    for eid,url in remove.items():
        require(eid in old,"unknown cancellation")
        catalog._url(url,city["hosts"])
    if not additions and not remove:return city
    for e in additions:
        for r in e.get("reviews",[]):
            host=catalog.urlsplit(r["url"]).hostname
            if host in REVIEW_SITES and host not in city["hosts"]:
                city["hosts"].append(host)
    result,_=update.merge(city,(additions,set(remove),{},[]),now,manual=True)
    return result


def process(path,root=None,at=None):
    """Stage both cities first. No partial changes on bad evidence."""
    root=root or catalog.ROOT
    ident=path.stem
    require(not path.is_symlink() and ops.IDENTIFIER.fullmatch(ident),"invalid packet path")
    if ops.path_for(ops.RUNS,ident).exists():return None
    now=at or datetime.now(catalog.CHINA)
    failure=None
    original_catalog=catalog.load(root)
    base=fingerprint(original_catalog)
    usage=start=None
    with TemporaryDirectory(dir=root.parent) as temp:
        after=Path(temp)/"content"
        shutil.copytree(root,after)
        try:
            require(path.stat().st_size<=196608,"oversize")
            packet=catalog.parse(path.read_bytes())
            require(isinstance(packet,dict) and set(packet)<={"base","started_at","cities","usage","failure"},
                    "bad packet keys")
            if packet.get("started_at"):
                t=datetime.fromisoformat(packet["started_at"].replace("Z","+00:00"))
                require(t.tzinfo and timedelta(0)<=now-t<=timedelta(days=1),"unreliable clock")
                start=t.isoformat()
            if packet.get("usage") is not None:
                ops.usage_info(packet["usage"])
                usage=packet["usage"]
            require(packet.get("base")==base,"stale catalog")
            failure=packet.get("failure")
            if failure is not None:
                require(failure in ops.FAILURES and not packet.get("cities"),"invalid failure")
            else:
                patch=packet["cities"]
                ids={c["id"] for c in catalog.load(root)["cities"]}
                require(isinstance(patch,dict) and set(patch)==ids,"cover each city in one packet")
                for slug in sorted(patch):
                    file=after/slug/"city.json"
                    source=catalog.validate(catalog.parse(file.read_bytes()),slug)
                    original=dump(source)
                    updated=edit(source,patch[slug],now)
                    if dump(updated)!=original:
                        file.write_text(json.dumps(updated,ensure_ascii=False,indent=2,allow_nan=False)+"\n",
                                        encoding="utf8",newline="\n")
                catalog.load(after)
        except (OSError,TypeError,KeyError,AttributeError,ValueError,IndexError,OverflowError) as err:
            failure="validation"
            print(f"{ident} rejected: {type(err).__name__}",file=sys.stderr)
        kwargs={"usage":usage,"started_at":start,"finished_at":now,"scope":"agent"}
        if not ident.startswith("local-"):
            kwargs["context"]=brief.compare(root.parent/"ops",base,dump(original_catalog))
        if failure:kwargs.update(status="failed",failure=failure)
        run=ops.record_run(root,after,ident,**kwargs)
        if not failure:
            for file in after.glob("*/city.json"):
                live=root/file.parent.name/"city.json"
                if file.read_bytes()!=live.read_bytes():file.replace(live)
        return run


if __name__=="__main__":
    if sys.argv[1:]==["apply"]:
        for file in sorted((ROOT/"inbox").glob("*.json")):
            receipt=process(file)
            if receipt:
                print(receipt["id"],receipt["status"],receipt["totals"])
        write_queue()
    elif sys.argv[1:]==["plan"]:
        write_queue()
    else:
        print(dump(queue()))
