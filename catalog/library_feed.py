"""同步湖北省图书馆影视预告。只读取公开列表，不访问条目中的链接。"""

from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from http.client import HTTPException
import re
import time
import unicodedata
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser


BASE = "https://www.library.hb.cn"
INDEX = BASE + "/hd/hdyg/ysyg/"
ROBOTS = BASE + "/robots.txt"
AGENT = "CityCue/1.0"
TZ = timezone(timedelta(hours=8))
LIMIT = 1_000_000
MAX_ROWS = 20
STAMP = re.compile(
    r"时间:(20\d{2})年(\d{1,2})月(\d{1,2})日"
    r"(?:\((?:周|星期)([一二三四五六日天])\))?(\d{1,2}):(\d{2})"
)


class _Listings(HTMLParser):
    """Keep independent h3 sections so incomplete entries cannot borrow a date."""

    def __init__(self, html):
        super().__init__()
        self.sections = []
        self.hidden = None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        if self.hidden:
            return
        if tag in {"head", "script", "noscript", "style", "template"}:
            self.hidden = tag
        elif tag == "h3":
            self.sections.append([])

    def handle_endtag(self, tag):
        if tag == self.hidden:
            self.hidden = None

    def handle_data(self, data):
        if self.sections and not self.hidden:
            self.sections[-1].append(data)


def _session(text, now, verified, include_cancelled=False):
    compact = re.sub(r"[\s\u200b]+", "", unicodedata.normalize("NFKC", text))
    if compact.count("时间:") != 1 or compact.count("地址:") != 1:
        return None
    header, _, rest = compact.partition("时间:")
    stamp, _, rest = rest.partition("地址:")
    place, _, synopsis = rest.partition("简介:")
    match = STAMP.fullmatch("时间:" + stamp)
    if not match or not re.fullmatch(r"(?:湖北)?省图书馆[三3]楼影视观摩厅", place):
        return None
    name = header.removeprefix("《").removesuffix("》")
    if (not 1 <= len(name) <= 70
            or re.search(r"取消|延期|暂停|停映|改期|联系人|电话|微信|@|\d{8,}|[<>]|https?:", name)):
        return None
    year, month, day, weekday, hour, minute = match.groups()
    try:
        start = datetime(*map(int, (year, month, day, hour, minute)), tzinfo=TZ)
    except ValueError:
        return None
    if start <= now or (weekday and "一二三四五六日"[start.weekday()] != weekday.replace("天", "日")):
        return None
    # 同一厅同一时刻仅对应一个场次。
    ident = "art-library-" + start.strftime("%Y%m%d%H%M")
    title = f"省图放映 · 《{name}》"
    if re.search(r"本场(?:活动|放映)?(?:已|临时)?(?:取消|延期|暂停|改期|停映)", synopsis):
        if include_cancelled:
            return {"id": ident, "title": title, "revoked": True}
        return None
    original = verified.get(ident)
    # 仅保留按原排片核实的免费场次，不从图书馆免费入馆推导票价。
    if (original and original["title"] == title
            and not re.search(r"购票|收费|票价|须预约|需付费", synopsis)):
        return dict(original, checked=now.date().isoformat())
    tags = ["室内", "图书馆", "影音"]
    if re.search("专辑|唱片|音乐欣赏|曲目", synopsis):
        tags.append("音乐")
        title = f"省图音乐欣赏 · 《{name}》"
    else:
        tags.extend(["影视", "放映"])
        if re.search("电影|影片|导演|执导|主演", synopsis):
            tags.extend(["电影", "观影"])
    return {
        "id": ident, "title": title, "kind": "休闲",
        "start": start.strftime("%Y-%m-%dT%H:%M"), "end": "",
        "district": "武昌区", "place": "湖北省图书馆三楼影视观摩厅",
        "price": None, "closed": [], "source": "湖北省图书馆", "url": INDEX, "extra": "",
        "note": "省图滚动更新排片。费用、预约要求和座位情况请向馆方确认。",
        "tags": tags, "deadline": False, "warning": "", "checked": now.date().isoformat(),
    }


def parse_list(html: str, now: datetime, *, include_cancelled=False, known=()) -> list[dict]:
    now = now.astimezone(TZ)
    verified = {row["id"]: row for row in known
                if row["url"] == INDEX and row.get("price") == 0}
    sessions = {}
    for parts in _Listings(html).sections[:MAX_ROWS]:
        item = _session("".join(parts), now, verified, include_cancelled)
        if item:
            # 同一时刻同一放映厅出现不同片名时，两条都不采信。
            key = item["id"]
            sessions[key] = item if sessions.get(key, item) == item else None
    return [sessions[key] for key in sorted(sessions) if sessions[key] is not None]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _read(url):
    if url not in (INDEX, ROBOTS):
        raise ValueError("非白名单地址")
    request = Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "identity"})
    with build_opener(_NoRedirect()).open(request, timeout=4) as response:
        if response.status != 200:
            raise OSError("未取得完整页面")
        raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError("页面超出大小限制")
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return raw.decode("gb18030")


def _pause():
    try:
        text = _read(ROBOTS)
    except HTTPError as exc:
        exc.close()
        if exc.code != 404:
            raise
        text = ""
    if "<" in text or (text.strip() and "user-agent:" not in text.lower()):
        raise ValueError("无法识别 robots.txt")
    rules = RobotFileParser(ROBOTS)
    rules.parse(text.splitlines())
    rate = rules.request_rate(AGENT)
    if not rules.can_fetch(AGENT, INDEX) or (rate and not rate.requests):
        return None
    delay = max(1, rules.crawl_delay(AGENT) or 0, rate.seconds / rate.requests if rate else 0)
    return delay if delay <= 5 else None


def collect(now: datetime, *, known=()) -> tuple[list[dict], list[str]]:
    try:
        delay = _pause()
        if delay is None:
            return [], ["湖北省图书馆：根据 robots.txt 跳过本次采集。"]
        time.sleep(delay)
        events = parse_list(_read(INDEX), now, include_cancelled=True, known=known)
        if not events:
            return [], ["湖北省图书馆：未识别到有效的未来场次，请查看原页。"]
        cancelled = sum(bool(e.get("revoked")) for e in events)
        return events, [f"湖北省图书馆：收录 {len(events)-cancelled} 场影音活动，变动 {cancelled} 场。"]
    except (OSError, ValueError, HTTPException) as exc:
        return [], [f"湖北省图书馆：读取失败（{type(exc).__name__}），请稍后重试。"]
