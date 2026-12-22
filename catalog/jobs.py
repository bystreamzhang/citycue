"""华科就业信息网的公开招聘会列表。仅提取公告标题、时间和场地。"""

import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urljoin
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

BASE = "https://job.hust.edu.cn"
INDEX = BASE + "/searchJob.do?fbsj=0&type=0"
ROBOTS = BASE + "/robots.txt"
AGENT = "CityCue/1.0"
TZ = timezone(timedelta(hours=8))
DETAIL = re.compile(re.escape(BASE) + r"/(?:zjob/([0-9]{1,20})\.htm|extxjh/([0-9]{1,20})\.do)")
STAMP = r"([0-9]{4}-[0-9]{1,2}-[0-9]{1,2}\s+[0-9]{1,2}:[0-9]{2})"
LIMIT = 1_000_000
MAX_DETAILS = 6


class _Page(HTMLParser):
    blocks = {"br", "p", "div", "li", "tr", "td", "h1", "h2", "h3", "h4", "h5", "section"}

    def __init__(self, html):
        super().__init__()
        self.parts = []
        self.links = {}
        self.hidden = None
        self.feed(html)
        self.close()
        text = unicodedata.normalize("NFKC", "".join(self.parts)).replace("\u200b", "")
        self.text = re.sub(r"[^\S\n]+", " ", text)

    def handle_starttag(self, tag, attrs):
        if not self.hidden and tag in {"script", "style", "noscript", "head"}:
            self.hidden = tag
        if not self.hidden and tag == "a":
            try:
                url = urljoin(INDEX, dict(attrs).get("href") or "")
            except ValueError:
                return
            if DETAIL.fullmatch(url):
                self.links[url] = None
        if tag in self.blocks:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == self.hidden:
            self.hidden = None
        if tag in self.blocks:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data.replace("\n", " "))


def _venue_key(place):
    return re.sub(r"\s+|华中科技大学", "", place).translate(str.maketrans("一二三四五六七八九", "123456789"))


def _end_time(text, start):
    explicit = re.search(r"结束时间\s*:\s*" + STAMP, text)
    if explicit:
        end = datetime.strptime(explicit[1], "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    else:
        # 部分双选会仅在正文列出结束时刻。只接受起始日期、时刻与页眉一致的区间。
        interval = re.search(
            r"会议时间\s*:\s*(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日"
            r"(?:\s*\(?(?:星期|周)[一二三四五六日天]\)?)?\s*"
            r"(\d{1,2}):(\d{2})\s*[-—–~至]\s*(\d{1,2}):(\d{2})", text)
        if not interval:
            return ""
        year, month, day, hour, minute, end_hour, end_minute = interval.groups()
        if (int(year or start.year), int(month), int(day), int(hour), int(minute)) != (
                start.year, start.month, start.day, start.hour, start.minute):
            raise ValueError("公告内时间不一致")
        end = start.replace(hour=int(end_hour), minute=int(end_minute))
    if end <= start:
        raise ValueError("无效的结束时间")
    return end.strftime("%Y-%m-%dT%H:%M")


def parse_detail(url: str, html: str, now: datetime) -> list[dict]:
    """仅接受两类公开详情页。放弃日期不完整、已开始或时间冲突的公告。"""
    ident = DETAIL.fullmatch(url)
    if not ident:
        return []
    text = _Page(html).text
    times = list(re.finditer(r"(?:举办|开始)时间\s*:\s*" + STAMP, text))
    if len(times) != 1:
        return []
    when = times[0]
    before = text[:when.start()].strip().splitlines()
    title = before[-1].strip() if before else ""
    if not (2 <= len(title) <= 160) or re.search(r"取消|延期|暂停|撤销|@|电话|联系人|1\d{10}", title):
        return []
    try:
        start = datetime.strptime(when[1], "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
        if start <= now.astimezone(TZ):
            return []
        end = _end_time(text, start)
    except ValueError:
        return []
    locations = re.findall(r"(?:举办|会议)地点\s*:\s*([^\n。；;]{1,100})", text[when.end():])
    places = {}
    for item in locations:
        clean = item.strip().removeprefix("华中科技大学").strip()
        if clean and not re.search(r"@|[0-9]{8,}|联系人|电话|微信|报名", clean):
            places.setdefault(_venue_key(clean), clean)
    if not places:
        return []
    place = next(iter(places.values()))
    subtype = "宣讲会" if ident[2] else "双选会" if "双选" in title else "招聘会"
    event = {
        "id": "job-" + (ident[1] or ident[2]), "title": title, "kind": "招聘",
        "start": start.strftime("%Y-%m-%dT%H:%M"), "end": end, "place": place,
        "source": "就业信息网", "url": url, "deadline": False, "warning": "",
        "note": "参会对象和入场要求请查看就业信息网原文。",
        "tags": (["就业", "校招", subtype]
                 + [x for x in ("本科", "硕士", "博士", "考研", "教育") if x in title]
                 + re.findall(r"20\d{2}届", title)),
    }
    if len(places) > 1:
        event["warning"] = "地点冲突：" + "、".join(list(places.values())[:2]) + "。请先向主办方核实。"
        same_building = all(x.startswith("大学生活动中心") for x in places)
        event["place"] = "大学生活动中心 · 楼层待核实" if same_building else "地点待核实"
    return [event]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _read(url):
    if url not in (ROBOTS, INDEX) and not DETAIL.fullmatch(url):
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


def _rules():
    try:
        contents = _read(ROBOTS)
    except HTTPError as exc:
        exc.close()
        if exc.code != 404:
            raise
        contents = ""
    if "<" in contents or (contents.strip() and "user-agent:" not in contents.lower()):
        raise ValueError("无法识别 robots.txt")
    rules = RobotFileParser(ROBOTS)
    rules.parse(contents.splitlines())
    return rules


def collect(now: datetime) -> tuple[list[dict], list[str]]:
    """每次只查首页及至多六条公告，不登录。调用方负责定期调度。"""
    events = []
    try:
        rules = _rules()
        rate = rules.request_rate(AGENT)
        pause = max(1, rules.crawl_delay(AGENT) or 0, rate.seconds / rate.requests if rate and rate.requests else 0)
        if pause > 5 or (rate and not rate.requests) or not rules.can_fetch(AGENT, INDEX):
            return [], ["就业信息网：根据 robots.txt 跳过本次采集。"]
        time.sleep(pause)
        page = _Page(_read(INDEX))
        if not page.links:
            if re.search(r"共\s*0\s*条记录", page.text):
                return [], ["就业信息网：列表显示 0 条记录。"]
            return [], ["就业信息网：未识别到列表，可能已更改页面结构。"]
        failures = skipped = 0
        for url in list(page.links)[:MAX_DETAILS]:
            if not rules.can_fetch(AGENT, url):
                skipped += 1
                continue
            time.sleep(pause)
            try:
                items = parse_detail(url, _read(url), now)
            except (OSError, ValueError, HTTPException):
                failures += 1
                continue
            skipped += int(not items)
            events.extend(items)
        more = max(0, len(page.links) - MAX_DETAILS)
        return events, [f"就业信息网：收录 {len(events)} 条，已过期、受限或未识别 {skipped} 条，"
                        f"读取失败 {failures} 条，超出本轮上限 {more} 条。"]
    except (OSError, ValueError, HTTPException) as exc:
        return events, [f"就业信息网：读取失败（{type(exc).__name__}），请稍后重试。"]
