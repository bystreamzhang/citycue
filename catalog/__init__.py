"""CityCue catalogue contract. No server, user data or model credentials required."""
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent / "content"
CHINA = timezone(timedelta(hours=8))
SLUG = re.compile(r"[a-z][a-z0-9-]{0,39}")
IDENT = re.compile(r"[a-z0-9][a-z0-9_-]{0,99}")
PERMIT = re.compile(r"(wh-42[0-9]{16})(?:-[0-9]+)?")
FILM = re.compile(r"art-library-[0-9]{12}")
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
STAMP = re.compile(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}(?:T[0-9]{2}:[0-9]{2})?")
REQUIRED = {"id", "title", "kind", "place", "source", "url", "start", "checked", "tags"}
BOOL_KEYS = {"deadline", "daily", "permanent", "from_price"}
OPTIONAL = {"end", "district", "price", "closed", "note", "warning", "extra", "team_min", "team_max",
            "geo", "poster", "reviews"}
CITY_FIELDS = {"id", "name", "hosts", "events", "updated"}


def _require(test, reason):
    if not test:
        raise ValueError(reason)


def _object(pairs):
    obj = dict(pairs)
    _require(len(pairs) == len(obj), "JSON 字段重复")
    return obj


def parse(raw):
    """Reject ambiguous duplicate keys instead of silently taking the last."""
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_object)


def today():
    return datetime.now(CHINA).date().isoformat()


def _text(value, limit=200):
    return (isinstance(value, str) and 0 < len(value) <= limit and value.strip() == value
            and not re.search(r"[\x00-\x1f\x7f<>\u2028-\u202e\u2066-\u2069\ud800-\udfff]", value))


def identifier(value):
    _require(isinstance(value, str) and IDENT.fullmatch(value)
             and value not in {"constructor", "prototype"}, "活动编号无效")
    return value


def _date(value):
    _require(isinstance(value, str) and len(value) == 10 and STAMP.fullmatch(value),
             "日期格式须为 YYYY-MM-DD")
    date.fromisoformat(value)
    return value


def _url(value, hosts):
    _require(_text(value, 2048) and not re.search(r"""[\s\\'"`]""", value), "来源地址格式异常")
    parts = urlsplit(value)
    _require(parts.scheme == "https" and parts.netloc in hosts, "来源须为已批准域名的 HTTPS 链接")


def evidence(e, hosts, as_of):
    """Require evidence for every enrichment. Missing data is allowed."""
    if "geo" in e:
        g = e["geo"]
        _require(isinstance(g, dict) and set(g) == {"lat","lon","label","source","precision"},
                 "坐标必须标注地点、精度与来源")
        _require(type(g["lat"]) in (int,float) and -85 <= g["lat"] <= 85
                 and type(g["lon"]) in (int,float) and -180 <= g["lon"] <= 180
                 and _text(g["label"],100) and g["precision"] in ("venue","area"), "地图数据无效")
        _url(g["source"],hosts)
    if "poster" in e:
        p = e["poster"]
        _require(isinstance(p,dict) and set(p)=={"url","source","credit"} and _text(p["credit"],100),
                 "宣传图缺少署名或出处")
        _url(p["url"],hosts)
        _url(p["source"],hosts)
    entries = e.get("reviews",[])
    _require(isinstance(entries,list) and len(entries)<=3, "仅保留最多三条体验")
    links=set()
    for entry in entries:
        _require(isinstance(entry,dict) and set(entry)=={"platform","url","summary","date","period"},
                 "体验缺少来源字段")
        _require(_text(entry["platform"],50) and _text(entry["summary"],220)
                 and entry["period"] in ("current","previous","venue")
                 and _date(entry["date"])<=as_of, "体验类型、日期或摘要异常")
        _url(entry["url"],hosts)
        _require(entry["url"] not in links, "同一体验不能重复")
        links.add(entry["url"])


def event(raw, hosts, as_of):
    """Validate and fill omitted optional fields, never infer prices or times."""
    _require(isinstance(raw, dict) and REQUIRED <= raw.keys(), "活动缺少必填字段")
    _require(not (raw.keys() - REQUIRED - OPTIONAL - BOOL_KEYS), "活动含未定义字段")
    e = {"end": "", "district": "", "price": None, "closed": [], "note": "", "warning": "",
         "extra": "", "deadline": False, **raw}
    identifier(e["id"])
    for key, limit in (("title", 200), ("kind", 30), ("place", 250), ("source", 90),
                       ("note", 500), ("warning", 300), ("district", 50)):
        if key in OPTIONAL and e[key] == "":
            continue
        _require(_text(e[key], limit), f"{key} 为空、超长或含控制符")
    _url(e["url"], hosts)
    if e["extra"] != "":
        _url(e["extra"], hosts)
    _require(_date(e["checked"]) <= as_of, "活动核实日期晚于目录日期")
    for key in ("start", "end"):
        stamp = e[key]
        if key == "end" and stamp == "":
            continue
        _require(isinstance(stamp, str) and STAMP.fullmatch(stamp), f"{key} 日期或时间格式异常")
        datetime.fromisoformat(stamp)
    lo, hi = e["start"], e["end"]
    _require(not hi or (len(hi) == len(lo) and lo <= hi), "起止时间精度不符或结束在前")
    for key in BOOL_KEYS:
        _require(type(e.get(key, False)) is bool, f"{key} 应为布尔值")
    _require(not e.get("daily") or (hi and len(lo) == 16 and lo[11:] < hi[11:]), "逐日开放时间无效")
    _require(not e.get("permanent") or (not hi and not e["deadline"]), "长期活动不设截止日")
    tags, closed = e["tags"], e["closed"]
    _require(isinstance(tags, list) and len(tags) <= 40 and all(_text(tag, 40) for tag in tags)
             and len(set(tags)) == len(tags), "活动标签无效或重复")
    _require(isinstance(closed, list) and all(type(n) is int and 0 <= n <= 6 for n in closed)
             and len(set(closed)) == len(closed) < 7, "闭馆日无效")
    price = e["price"]
    _require(price is None or (type(price) in (int, float) and 0 <= price <= 1_000_000), "票价无效")
    _require(not e.get("from_price") or (price and price > 0), "起价必须大于 0")
    _require("免费" not in tags or price == 0, "免费标签须有零元票价")
    if "team_min" in e or "team_max" in e:
        _require(all(type(e.get(k)) is int for k in ("team_min", "team_max"))
                 and 1 <= e["team_min"] <= e["team_max"], "队伍人数不符")
    evidence(e, hosts, as_of)
    return e


def blocked(row, withdrawn, films):
    eid = row["id"]
    permit = PERMIT.fullmatch(eid)
    return (eid in withdrawn or (permit and permit[1] in withdrawn)
            or row["title"] in films.get(eid, ()))


def session(row):
    def norm(s):
        return re.sub(r"\W+", "", s).casefold()
    return norm(row["title"]), row["start"], norm(row["place"])


def validate(data, slug):
    _require(isinstance(data, dict) and CITY_FIELDS <= data.keys()
             and not (data.keys() - CITY_FIELDS - {"withdrawn", "cancelled_films"}), "城市字段不完整或有未知字段")
    _require(SLUG.fullmatch(slug) and data["id"] == slug, "城市编号与目录不一致")
    _require(_text(data["name"], 40), "城市名称异常")
    _require(_date(data["updated"]) <= today(), "不得标注未来更新日期")
    hosts = data["hosts"]
    _require(isinstance(hosts, list) and hosts and all(isinstance(h, str) and HOST.fullmatch(h) for h in hosts)
             and len(set(hosts)) == len(hosts), "来源域名无效或重复")
    withdrawn = data.get("withdrawn", [])
    _require(isinstance(withdrawn, list) and all(identifier(key) for key in withdrawn)
             and len(withdrawn) == len(set(withdrawn)), "撤销列表无效")
    films = data.get("cancelled_films", {})
    _require(isinstance(films, dict) and all(FILM.fullmatch(key) and isinstance(values, list)
             and all(_text(item) for item in values) for key, values in films.items()), "放映变更记录异常")
    _require(isinstance(data["events"], list), "events 必须是数组")
    rows = []
    ids, keys = set(), set()
    for i, raw in enumerate(data["events"], 1):
        try:
            row = event(raw, hosts, data["updated"])
            if "geo" in row and slug in ("wuhan","fuzhou"):
                lat,lon=(30.59,114.3) if slug=="wuhan" else (26.08,119.3)
                _require(abs(row["geo"]["lat"]-lat)<1.5 and abs(row["geo"]["lon"]-lon)<1.8,
                         "坐标明显超出城市范围")
            _require(row["id"] not in ids, "编号重复")
            key = session(row)
            _require(key not in keys, "同场活动重复")
            _require(not blocked(row, withdrawn, films), "活动已撤销")
        except ValueError as exc:
            raise ValueError(f"{slug} 第 {i} 项 · {exc}") from exc
        ids.add(row["id"])
        keys.add(key)
        rows.append(row)
    return {**data, "events": rows, "withdrawn": withdrawn, "cancelled_films": films}


def load(root=ROOT):
    """Build public payload. Publishing rules and tombstones stay in the source tree."""
    cities = []
    for folder in sorted(Path(root).iterdir()):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        file = folder / "city.json"
        _require(not folder.is_symlink() and not file.is_symlink(), "目录与城市文件不能使用符号链接")
        data = validate(parse(file.read_bytes()), folder.name)
        cities.append({k: data[k] for k in ("id", "name", "updated", "events")})
    _require(cities, "目录里没有城市")
    return {"cities": cities}
