"""武汉营业性演出公示。公示只能证明演出获批，不保证在售或如期举行。"""
from concurrent.futures import ThreadPoolExecutor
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

EAST = "https://www.wehdz.gov.cn/2022/ggxw_68627/tz_68628/"
WEST = "https://www.qiaokou.gov.cn/qkxw/tzgg/"
# Each district has a different column order. Use header labels, never row offsets.
SITES = {EAST: ("东湖高新区政务网", "东湖高新区"), WEST: ("硚口区人民政府", "硚口区")}
LOCAL = timezone(timedelta(hours=8))
AGENT = "CityCue/1.0"
MAX_BYTES = 1_500_000
MAX_NOTICES = 4
PROBLEM = (OSError, ValueError, HTTPException)
PERMIT = re.compile(r"(?<!\d)42\d{6}20\d{8}(?!\d)")
VOID = re.compile(r"注销|撤[回销]|吊销|取消|作废|不予许可|不予批准|停演|延期|暂缓|中止")
NOTICE = re.compile(r"营业性演出.*(?:审批|许可|撤销|注销|取消)")
DATE = r"20\d{2}/\d{1,2}/\d{1,2}"
SLOT = re.compile(rf"(?:(?P<day>{DATE})\s+)?(?P<start>\d{{1,2}}:\d{{2}})\s*[-—–~至]\s*(?P<end>\d{{1,2}}:\d{{2}})")


def _is_notice(index, url):
    return index in SITES and re.fullmatch(
        re.escape(index) + r"20[0-9]{4}/t20[0-9]{6}_[0-9]{4,12}\.shtml", url) is not None


def _clean(value):
    return " ".join(unicodedata.normalize("NFKC", value).replace("\u200b", "").split())


class _Page(HTMLParser):
    """Read visible links and table cells, including those split by formatting tags."""
    def __init__(self, html):
        super().__init__()
        self.anchors, self.rows, self.paragraphs = [], [], []
        self._link = self._cell = self._row = self._skip = None
        self._line = []
        self.feed(html)
        self.close()
        self._flush()

    def _flush(self):
        if self._line:
            self.paragraphs.append(_clean("".join(self._line)))
            self._line = []

    def handle_starttag(self, tag, attrs):
        if not self._skip and tag in {"script", "style", "noscript", "head"}:
            self._skip = tag
        if self._skip:
            return
        if tag == "a":
            a = dict(attrs)
            self._link = (a.get("href") or "", [a.get("title") or ""])
        elif tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._cell = []
        elif tag in ("br", "p", "div"):
            if self._cell is not None:
                self._cell.append(" ")
            else:
                self._flush()

    def handle_endtag(self, tag):
        if self._skip:
            if tag == self._skip:
                self._skip = None
            return
        if tag == "a" and self._link:
            href, parts = self._link
            self.anchors.append((href, _clean("".join(parts))))
            self._link = None
        elif tag in ("td", "th") and self._cell is not None:
            if self._row is not None:
                self._row.append(_clean("".join(self._cell)))
            self._cell = None
        elif tag == "tr" and self._row:
            self.rows.append(self._row)
            self._row = None
        elif tag in ("p", "div") and self._cell is None:
            self._flush()

    def handle_data(self, data):
        if self._skip:
            return
        if self._link:
            self._link[1].append(data)
        if self._cell is not None:
            self._cell.append(data)
        else:
            self._line.append(data)


def _links(index, page):
    result = {}
    for href, title in page.anchors:
        if not NOTICE.search(title.replace(" ", "")):
            continue
        try:
            url = urljoin(index, href)
        except ValueError:
            continue
        if _is_notice(index, url):
            result[url] = title
    return sorted(result.items(), reverse=True)[:MAX_NOTICES]


def _schedule(raw):
    """Return distinct sessions with a stable order. Never expand a date range into guessed shows."""
    raw = raw.replace("年", "/").replace("月", "/").replace("日", " ")
    raw = re.sub(r"\s*[,;:]?\s*共?\s*\d+\s*场\s*;?\s*$", "", raw).strip()
    if re.fullmatch(DATE, raw):
        return [(datetime.strptime(raw, "%Y/%m/%d").date().isoformat(), "")]
    slots, date = [], None
    while raw:
        match = SLOT.match(raw)
        if not match or len(slots) == 64:
            return []
        date = match["day"] or date
        if not date:
            return []
        start, end = (datetime.strptime(f"{date} {match[key]}", "%Y/%m/%d %H:%M")
                      for key in ("start", "end"))
        if start.hour >= 18 and end.hour < 4:
            end += timedelta(days=1)
        if end <= start:
            return []
        slots.append((start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes")))
        raw = raw[match.end():].lstrip(" ,、;")
    # Keep permit suffixes stable when a page repeats or reorders the times.
    return sorted(set(slots))


def _location(place):
    if "光谷步行街" in place and "沃克斯酒吧" in place:
        stage = "小舞台" if "小舞台" in place else "主舞台" if "主舞台" in place else ""
        return ("武汉 VOX LIVEHOUSE · 光谷步行街 " + stage).strip()
    if "K11购物艺术中心" in place and "L601" in place:
        return "武汉 K11 购物艺术中心 L6 层 L601"
    return place.removeprefix("湖北省").removeprefix("武汉市")


def _read_rows(index, url, page, now, withdrawn, void_notice=False):
    now = now.astimezone(LOCAL)
    source, district = SITES[index]
    fields = []
    found = False
    rows = []
    cutoff = now.isoformat(timespec="minutes")[:16]
    for line in page.paragraphs:
        compact = line.replace(" ", "")
        if VOID.search(compact) or void_notice:
            withdrawn.update("wh-" + i for i in PERMIT.findall(compact))
    for cells in page.rows:
        header = [c.replace(" ", "").replace("演出场所", "演出地点") for c in cells]
        if {"演出名称", "演出时间", "演出地点", "行政许可决定文书号"} <= set(header):
            fields = header
            continue
        compact = "|".join(header)
        if VOID.search(compact) or void_notice:
            withdrawn.update("wh-" + i for i in PERMIT.findall(compact))
            continue
        if not fields:
            continue
        row = dict(zip(fields, cells))
        permit = row.get("行政许可决定文书号", "").replace(" ", "")
        title, place = row.get("演出名称", ""), row.get("演出地点", "")
        if not PERMIT.fullmatch(permit) or not title or not place or "武汉" not in place:
            continue
        if len(title) > 160 or len(place) > 240 or re.search(r"电话|联系人|1\d{10}|@", title + place):
            continue
        when = row.get("演出时间", "")
        try:
            slots = _schedule(when)
        except ValueError:
            continue
        if not slots:
            continue
        found = True
        site = _location(place)
        keywords = ["音乐会", "巡演", "音乐节", "乐队", "民谣", "蓝调", "摇滚", "话剧", "脱口秀",
                    "相声", "演唱会", "跨年", "光谷", "VOX", "钢琴", "亲子", "吉他", "小剧场"]
        tags = [k for k in keywords if k in title + site]
        if "VOX" in tags:
            tags += ["Livehouse", "音乐", "洪山区"]
        for n, (start, end) in enumerate(slots, 1):
            if start < cutoff[:10] or ("T" in start and start <= cutoff):
                continue
            note = "根据演出许可整理。"
            if not end:
                note += "仅公布日期，尚未核实开场时间。"
            rows.append(dict(
                id="wh-" + permit + (f"-{n}" if n > 1 else ""),
                title=title, kind="演出", start=start, end=end, district=district,
                place=site, price=None, source=source, url=url, note=note, tags=tags,
                warning="演出获批不代表仍有票，请向主办方确认票价与最新场次。",
                extra="", deadline=False, checked=cutoff[:10]))
    return rows, found


def _dedupe(items, withdrawn):
    result, seen = [], set()
    for e in items:  # Feed pages are already newest first.
        permit = e["id"].split("-")[1]
        key = (re.sub(r"\W", "", e["title"].lower()), e["start"], e["place"])
        if "wh-" + permit in withdrawn or key in seen or e["id"] in seen:
            continue
        seen.update((key, e["id"]))
        result.append(e)
    return result


def parse_detail(url: str, html: str, now: datetime, revoked=None) -> list[dict]:
    index = next((i for i in SITES if _is_notice(i, url)), None)
    if index is None:
        return []
    withdrawn = set() if revoked is None else revoked
    items, _ = _read_rows(index, url, _Page(html), now, withdrawn)
    return _dedupe(items, withdrawn)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _robots_url(index):
    return urljoin(index, "/robots.txt")


def _fetch(index, url):
    if index not in SITES or (url not in (index, _robots_url(index)) and not _is_notice(index, url)):
        raise ValueError("地址不在公开公示列表中")
    req = Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "identity"})
    with build_opener(_NoRedirect()).open(req, timeout=4) as response:
        if response.status != 200:
            raise OSError("未取得完整页面")
        data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("页面过大")
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return data.decode("gb18030")


def _rules(index):
    url = _robots_url(index)
    try:
        body = _fetch(index, url)
    except HTTPError as exc:
        exc.close()
        if exc.code != 404:
            raise
        body = ""
    if "<" in body or (body.strip() and "user-agent:" not in body.lower()):
        raise ValueError("无法识别 robots.txt")
    rules = RobotFileParser(url)
    rules.parse(body.splitlines())
    rate = rules.request_rate(AGENT)
    if rate and not rate.requests:
        raise ValueError("请求频率为零")
    pause = max(1, rules.crawl_delay(AGENT) or 0, rate.seconds / rate.requests if rate else 0)
    return rules, pause


def _poll(index, now):
    events, withdrawn = [], set()
    name = SITES[index][0]
    try:
        rules, pause = _rules(index)
        if pause > 5 or not rules.can_fetch(AGENT, index):
            return [], withdrawn, f"{name}：按 robots.txt 规则跳过。"
        time.sleep(pause)
        links = _links(index, _Page(_fetch(index, index)))
        if not links:
            return [], withdrawn, f"{name}：首页未识别到演出公示。"
        skipped = failed = unparsed = 0
        for url, heading in links:
            if not rules.can_fetch(AGENT, url):
                skipped += 1
                continue
            time.sleep(pause)
            try:
                page = _Page(_fetch(index, url))
                before = len(withdrawn)
                items, found = _read_rows(index, url, page, now, withdrawn, bool(VOID.search(heading)))
                events.extend(items)
                unparsed += int(not found and len(withdrawn) == before)
            except PROBLEM:
                failed += 1
        events = _dedupe(events, withdrawn)
        status = (f"{name}：{len(events)} 场获批演出，撤销或暂停 {len(withdrawn)} 项，"
                  f"读取失败 {failed} 页，未解析 {unparsed} 页，受限 {skipped} 页。")
    except PROBLEM as exc:
        status = f"{name}：采集失败（{type(exc).__name__}）。"
    return events, withdrawn, status


def collect(now: datetime, revoked: set[str] | None = None) -> tuple[list[dict], list[str]]:
    """独立读取两个官网。revoked 收集明确取消的许可主 ID，供上层下架历史记录。"""
    withdrawn = set() if revoked is None else revoked
    rows, logs = [], []
    with ThreadPoolExecutor(max_workers=2) as workers:
        tasks = [workers.submit(_poll, index, now) for index in SITES]
        for task in tasks:
            items, void, message = task.result()
            rows.extend(items)
            withdrawn.update(void)
            logs.append(message)
    return _dedupe(rows, withdrawn), logs
