"""Wuhan leisure listings. Only structured facts are read, never article bodies."""
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from http.client import HTTPException
import re
import time
import unicodedata
from urllib.error import HTTPError
from urllib.parse import urljoin
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

WUHAN = timezone(timedelta(hours=8))
HOME = "https://wh.bendibao.com/xiuxian/"
ROBOTS = "https://wh.bendibao.com/robots.txt"
BOT = "CityCue"
LIMIT = 1_500_000
PAGES = {
    HOME: "综合",
    HOME + "shiji/": "市集",
    HOME + "zhanlan/": "展览",
    HOME + "zhanhui/": "展会",
    HOME + "yinyueyanchu/": "音乐演出",
    HOME + "juchangyanchu/": "剧场演出",
    HOME + "minsuhuodong/": "民俗活动",
    HOME + "tiyusaishi/": "体育赛事",
    HOME + "shilinghuodong/": "时令活动",
    HOME + "guangyingyanchu/": "光影演出",
    HOME + "xingquhuodong/": "兴趣活动",
    HOME + "xuexiaokaifang/": "开放活动",
}
DETAIL = re.compile(r"https?://wh\.bendibao\.com/xiuxian/(\d{6,8})/(\d{1,12})\.shtm")
DISTRICT = re.compile(r"江岸区|江汉区|硚口区|汉阳区|武昌区|青山区|洪山区|东西湖区|汉南区|蔡甸区|江夏区|黄陂区|新洲区")
DAY = r"20\d{2}[./-]\d{1,2}[./-]\d{1,2}"
SEPARATOR = r"[-~—–至]+"
HOUR = r"\d{1,2}:\d{2}"
PRICE_FIELD = "活动票价|活动门票|活动价格|活动费用|门票价格|门票费用|票价|门票|价格|费用"
PRICE = re.compile(rf"^(?:{PRICE_FIELD})\s*:?\s*")
TAGS = ("演唱会", "戏剧", "话剧", "音乐节", "音乐会", "脱口秀", "漫展", "动漫", "游戏",
        "夜市", "美食", "国风", "非遗", "灯会", "跨年", "冰雪", "摄影", "艺术", "博物馆",
        "美术馆", "亲子", "儿童", "徒步", "露营", "骑行", "马拉松", "市集", "光谷", "东湖")


class _Listing(HTMLParser):
    """Keep short, visible text runs in document order and their anchor href."""
    def __init__(self, raw):
        super().__init__()
        self.hidden = 0
        self.href = ""
        self.rows = []
        self.feed(raw)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "head", "template"}:
            self.hidden += 1
        elif tag == "a":
            self.href = dict(attrs).get("href") or ""

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript", "head", "template"}:
            self.hidden = max(0, self.hidden - 1)
        elif tag == "a":
            self.href = ""

    def handle_data(self, data):
        if self.hidden:
            return
        for line in data.splitlines():
            value = " ".join(unicodedata.normalize("NFKC", line).split())
            if value:
                self.rows.append((value, self.href))


def _date(value):
    return datetime.strptime(re.sub(r"[./]", "-", value), "%Y-%m-%d").date()


def _sessions(raw, now):
    """Return date intervals, or separate sessions for lists of discrete days."""
    raw = re.sub(r"(\d{4})年(\d+)月(\d+)日", r"\1.\2.\3", raw.strip())
    raw = re.sub(r"\s*([~—–至-])\s*", r"\1", raw)
    interval = re.fullmatch(f"({DAY}){SEPARATOR}({DAY})", raw)
    if interval:
        first, last = map(_date, interval.groups())
        if last < first or last < now.date():
            return []
        return [(first.isoformat(), last.isoformat() if first != last else "", "")]
    timed = re.fullmatch(rf"({DAY})\s+({HOUR})(?:{SEPARATOR}({HOUR}))?", raw)
    if timed:
        def stamp(value):
            day = _date(timed[1])
            return datetime.combine(day, datetime.strptime(value, "%H:%M").time(), WUHAN)
        starts, ends = stamp(timed[2]), stamp(timed[3]) if timed[3] else None
        if (ends and ends <= starts) or (ends or starts) <= now:
            return []
        fmt = "%Y-%m-%dT%H:%M"
        return [(starts.strftime(fmt), ends.strftime(fmt) if ends else "", "")]
    if not re.fullmatch(rf"{DAY}(?:[、,\s]+{DAY}){{0,24}}", raw):
        return []  # no open-ended exhibitions, inferred years or partial calendars
    days = sorted({_date(s) for s in re.findall(DAY, raw)})
    return [(d.isoformat(), "", d.strftime("-%Y%m%d") if len(days) > 1 else "")
            for d in days if d >= now.date()]


def _price(rows):
    # A free gift, free storage or a sales link is not proof of free entry.
    values = []
    for i, row in enumerate(rows):
        if PRICE.match(row):
            value = PRICE.sub("", row)
            # Card templates can wrap numbers, currency and 起 in separate spans.
            for part in rows[i+1:i+7]:
                if not value or re.fullmatch(r"[0-9.¥元起售人/\-~—–至]+", part):
                    value += part
                else:
                    break
            values.append(value.replace(" ", ""))
    if len(set(values)) != 1:
        return None, False
    value = values[0]
    if value in {"免费", "免票", "免费入场", "免费开放", "免费预约", "免门票"}:
        return 0, False
    number = r"(\d{1,5}(?:\.\d{1,2})?)"
    m = re.fullmatch(rf"¥?{number}元?(?:{SEPARATOR}¥?{number}元?)?(起|起售)?(?:/人)?", value)
    if not m or (m[2] and float(m[2]) < float(m[1])):
        return None, False
    amount = float(m[1])
    minimum = bool(m[2] or m[3])
    if minimum and amount == 0:
        return None, False  # a range that includes zero can have eligibility limits
    return (int(amount) if amount.is_integer() else amount), minimum


def _category(title, section):
    for pattern, kind in [
        ("亲子|儿童剧|童话剧", "亲子"),
        ("市集|夜市|集市|庙会", "市集"),
        ("演唱会|音乐|演出|舞剧|话剧|剧场|相声|脱口秀|戏曲", "演出"),
        ("展览|画展|双年展|邀请展|艺术展|博览|动漫|漫展|影像|摄影展|展会", "展览"),
        ("露营|户外|徒步|骑行|登山|马拉松|花海|赏花|体育赛事", "户外"),
    ]:
        if re.search(pattern, title + " " + section):
            return kind
    return "休闲"


def _extract(url, html, now):
    if url not in PAGES or len(html) > LIMIT:
        return [], 0
    rows = _Listing(html).rows
    marks = [i for i, (value, _) in enumerate(rows) if value.rstrip(" :") == "推荐指数" and i]
    section = PAGES[url]
    events = {}
    skipped = 0
    previous = 0
    for idx, mark in enumerate(marks):
        for text, _ in rows[previous:mark-1]:
            if text in {"演唱会", "音乐节", "时令活动", "民俗活动", "休闲展览", "博览展会",
                        "剧场演出", "体育赛事", "商场市集", "光影演出", "亲子活动"}:
                section = text
        previous = mark
        next_title = marks[idx+1] - 1 if idx+1 < len(marks) else len(rows)
        title = rows[mark-1][0]
        block = []
        article = None
        for value, href in rows[mark:next_title]:
            if value.startswith(("活动亮点", "周边活动", "展开更多", "温馨提示", "关注我们")):
                break
            if "查看攻略" in value and href:
                try:
                    article = DETAIL.fullmatch(urljoin(url, href))
                except ValueError:
                    pass
            block.append(value)
        if not article or len(title) > 130 or re.search(r"已取消|延期|@|1[3-9]\d{9}", title):
            skipped += 1
            continue
        data = " ".join(block)
        when = re.search(rf"活动时间\s*:?\s*(.+?)(?=\s*(?:嘉宾阵容|活动地址|活动地点|{PRICE_FIELD}|$))", data)
        place = ""
        for i, value in enumerate(block):
            location = re.fullmatch(r"(?:活动地址|活动地点)\s*:?\s*(.*)", value)
            if location:
                place = location[1] or (block[i+1] if i+1 < len(block) else "")
                break
        if (not when or not place or len(place) > 90
                or re.search(r"待定|另行通知|@|1[3-9]\d{9}|https?:|孝感|黄石|咸宁|鄂州|宜昌", place)):
            skipped += 1
            continue
        try:
            sessions = _sessions(when[1], now.astimezone(WUHAN))
        except ValueError:
            sessions = []
        if not sessions:
            skipped += 1
            continue
        price, minimum = _price(block)
        district = DISTRICT.search(place)
        tags = [tag for tag in TAGS if tag in title + place]
        if "动漫" in tags and "漫展" not in tags:
            tags.append("漫展")
        kind = _category(title, section)
        note = ("票价未核实。" if price is None else
                f"起价 {price} 元，其他票档可能更高。" if minimum else "")
        note += "出发前请向主办方核实开放时段和预约要求。"
        for start, end, suffix in sessions:
            ident = f"bdb-{article[2]}{suffix}"
            events.setdefault(ident, dict(
                id=ident, title=title, kind=kind, start=start, end=end, place=place,
                source="武汉本地宝", url=f"{HOME}{article[1]}/{article[2]}.shtm",
                district=district[0] if district else "", price=price, from_price=minimum,
                tags=tags, note=note, warning="", deadline=False,
            ))
    return list(events.values()), skipped


def _deduplicate(events):
    """Prefer enumerated dates when a second concert card covers the exact run.

    Preserve shows in different venues, timed performances and incomplete runs.
    """
    def key(event):
        return event["title"], event["place"].removesuffix("主体育场")

    dates = {}
    for event in events:
        if event["kind"] == "演出" and not event["end"] and len(event["start"]) == 10:
            dates.setdefault(key(event), set()).add(event["start"])
    result = []
    for event in events:
        if (event["kind"] == "演出" and len(event["end"]) == 10
                and key(event) in dates):
            start = _date(event["start"])
            span = (_date(event["end"]) - start).days + 1
            if 1 < span <= 25 and all((start + timedelta(days=i)).isoformat()
                                      in dates[key(event)] for i in range(span)):
                continue
        result.append(event)
    return result


def parse_listing(url: str, html: str, now: datetime) -> list[dict]:
    return _deduplicate(_extract(url, html, now)[0])


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _get(url):
    if url != ROBOTS and url not in PAGES:
        raise ValueError("仅允许读取武汉活动列表")
    req = Request(url, headers={"User-Agent": BOT+"/1.0", "Accept-Encoding": "identity"})
    with build_opener(_NoRedirect()).open(req, timeout=5) as response:
        if response.status != 200 or response.headers.get_content_type() not in {
                "text/html", "text/plain", "application/xhtml+xml"}:
            raise ValueError("内容类型异常")
        raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError("页面过大")
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return raw.decode("gb18030")


def collect(now: datetime) -> tuple[list[dict], list[str]]:
    """Only fetch curated public list pages, sequentially, honoring robots."""
    rules = RobotFileParser(ROBOTS)
    try:
        try:
            robots = _get(ROBOTS)
        except HTTPError as exc:
            exc.close()
            if exc.code not in {404, 410}:
                raise
            robots = ""
        if "<" in robots or (robots.strip() and "user-agent:" not in robots.lower()):
            raise ValueError("无法识别站点规则")
        rules.parse(robots.splitlines())
        rate = rules.request_rate(BOT)
        pause = max(1, rules.crawl_delay(BOT) or 0, rate.seconds/rate.requests if rate and rate.requests else 0)
        if pause > 5 or (rate and not rate.requests):
            return [], ["武汉本地宝 · 站点请求频率限制，跳过该源"]
    except (OSError, HTTPException, ValueError):
        return [], ["武汉本地宝 · 读取站点规则失败，跳过该源"]
    records, failures, blocked = {}, [], []
    skipped = 0
    for url, label in PAGES.items():
        if not rules.can_fetch(BOT, url):
            blocked.append(label)
            continue
        time.sleep(pause)
        try:
            rows, excluded = _extract(url, _get(url), now)
            if not rows and not excluded:
                failures.append(label)
            skipped += excluded
            for row in rows:
                records.setdefault(row["id"], row)
        except HTTPError as exc:
            exc.close()
            failures.append(label)
            if exc.code in {401, 403, 429, 503}:
                blocked.extend(list(PAGES.values())[list(PAGES).index(url)+1:])
                break
        except (OSError, HTTPException, ValueError, AssertionError):
            failures.append(label)
    events = _deduplicate(list(records.values()))
    state = f"武汉本地宝 · 收录 {len(events)} 场，过期或信息不完整跳过 {skipped} 项"
    if failures:
        state += "，读取失败或无可识别活动：" + "、".join(failures)
    if blocked:
        state += "，访问受限：" + "、".join(blocked)
    return events, [state]
