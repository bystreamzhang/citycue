"""Read a bounded sample of public HUST notices. All dates use Wuhan time."""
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

WUHAN = timezone(timedelta(hours=8))
BOT = "CityCue"
MAX_BYTES = 1_200_000
MAX_DETAILS = 5
SITES = {
    # subdomain: (display name, first listing page, notice channel)
    "sse": ("软件学院", "/index/xshd.htm", "1077"),
    "cm": ("管理学院", "/index/xshd.htm", "1696"),
    "maths": ("数学与统计学院", "/kxyj/xsbg.htm", "1293"),
    "civil": ("土木与水利工程学院", "/index/xsdt.htm", "1376"),
    "energy": ("能源与动力工程学院", "/xsfc/cxcy.htm", "1116"),
    "eco": ("经济学院", "/rcpy/xsgz/xstz.htm", "1004"),
}
DATE = r"(20\d\d)[年./-](\d{1,2})[月./-](\d{1,2})日?"
CLOCK = r"(\d{1,2}):(\d{2})(?::00)?"
WHEN = re.compile(
    r"(?:讲座时间|报告时间|活动时间|(?<![\u4e00-\u9fff])时间):?" + DATE +
    r"(?:\((?:星期|周)[一二三四五六日天]\))?(上午|下午|晚上)?" + CLOCK +
    r"(?:[-~—至–]+" + CLOCK + r")?(?![\d:\-~—至–])"
)


class _Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.parts, self.links, self.heading = [], [], []
        self.skip = self.in_title = False
        self.feed(html)
        self.close()
        self.lines = [" ".join(s.split()) for s in "".join(self.parts).splitlines() if s.strip()]

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip = True
        if self.skip:
            return
        if tag == "title":
            self.in_title = True
        if tag == "a":
            self.links.append(dict(attrs).get("href") or "")
        if tag in {"br", "td", "tr", "p", "div", "li", "h1", "h2", "h3", "h4"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip = False
        if tag == "title":
            self.in_title = False
        if tag in {"td", "tr", "p", "div", "li", "h1", "h2", "h3", "h4"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            (self.heading if self.in_title else self.parts).append(data)


def _detail_id(site, url):
    channel = SITES[site][2]
    return re.fullmatch(rf"https://{site}\.hust\.edu\.cn/info/{channel}/([0-9]{{1,10}})\.htm", url)


def _deadline(text):
    # Only dates unambiguously tied to a submission or registration are eligible.
    found = set()
    for m in re.finditer(DATE + "(?:" + CLOCK + r")?(?=前|之前|截止)", text):
        around = text[max(0, m.start()-60):m.end()+14]
        if re.search("提交|报名|报送|申报|填报", around):
            found.add(m.groups())
    if len(found) != 1:
        return None
    year, month, day, hour, minute = found.pop()
    d = datetime(int(year), int(month), int(day), int(hour or 0), int(minute or 0))
    return d.isoformat(timespec="minutes") if hour else d.date().isoformat()


def _lecture(text):
    matches = list(WHEN.finditer(text))
    if len(matches) != 1:
        return None
    y, m, d, period, h, minute, h2, min2 = matches[0].groups()
    def local_hour(s):
        hh = int(s)
        if (period == "上午" and hh > 12) or (period == "晚上" and hh == 12):
            raise ValueError("conflicting hour and period")
        return hh + 12 if period in ("下午", "晚上") and hh < 12 else hh
    start = datetime(int(y), int(m), int(d), local_hour(h), int(minute))
    end = start.replace(hour=local_hour(h2), minute=int(min2)) if h2 else None
    if end and end <= start:
        return None
    return start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes") if end else ""


def parse_detail(url: str, html: str, now: datetime) -> list[dict]:
    """Parse a single allowed URL. A publication date alone never implies an event."""
    for site, (source, _, _) in SITES.items():
        match = _detail_id(site, url)
        if match:
            break
    else:
        return []
    if len(html) > MAX_BYTES:
        return []
    page = _Page(unicodedata.normalize("NFKC", html))
    title = " ".join("".join(page.heading).split())
    title = re.sub(r"\s*[-_|—]\s*(?:华中科技大学|"+source+r").*$", "", title)
    lines = [re.sub(r"\s+", "", line) for line in page.lines]
    text = re.split("上一篇:|下一篇:|上一条:|下一条:", "\n".join(lines))[0]
    if (not title or re.search(r"公示|获奖名单|结果公布|@|1[3-9]\d{9}", title)
            or re.search(r"已取消|延期举行|延期举办", title + text)):
        return []
    deadline = site in {"energy", "eco"}
    place, end = "", ""
    try:
        if deadline:
            if not re.search("竞赛|大赛|挑战赛|校赛|实践赛", title):
                return []
            start = _deadline(text.replace("\n", ""))
            if not start:
                return []
            note = "学院通知中的材料或报名截止节点。请核对参赛资格、阶段和提交方式。"
            if len(start) == 10:
                note += "未注明时刻，请提前提交。"
        else:
            when = _lecture(re.sub(r"时间:?\n", "时间:", text))
            if not when:
                return []
            start, end = when
            locations = set()
            for i, line in enumerate(lines):
                m = re.fullmatch(r"(?:讲座位置|活动地址|报告地点|讲座地点|地点):?(.*)", line)
                if m:
                    locations.add(m[1] or (lines[i+1] if i+1 < len(lines) else ""))
            if len(locations) != 1:
                return []
            place = locations.pop()
            if not place or len(place) > 65 or re.search(r"北京|上海|广州|深圳|南京|杭州|待定|另行通知|@|1[3-9]\d{9}", place):
                return []
            if re.search("腾讯会议|会议号|Zoom|线上|https?://", place, re.I):
                place = "线上，入口见原文"
            note = "请查看学院原文，确认入场要求与最新安排。"
    except ValueError:
        return []
    current = now.astimezone(WUHAN).replace(tzinfo=None)
    if len(start) == 10:
        if start <= current.date().isoformat():
            return []
    elif datetime.fromisoformat(start) <= current:
        return []
    tags = [k for k in ["人工智能", "具身智能", "数学", "机器人", "管理", "经济", "数据", "材料"] if k in title]
    return [dict(id=f"{site}-{match[1]}", title=title[:150], kind="比赛" if deadline else "讲座",
                 start=start, end=end, place=place or "提交方式见原文", source=source, url=url,
                 note=note, tags=tags, deadline=deadline, warning="")]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _get(url):
    if not any(url in (f"https://{s}.hust.edu.cn{p}", f"https://{s}.hust.edu.cn/robots.txt")
               or _detail_id(s, url) for s, (_, p, _) in SITES.items()):
        raise ValueError("untrusted URL")
    request = Request(url, headers={"User-Agent": BOT+"/1.0"})
    with build_opener(_NoRedirect).open(request, timeout=5) as response:
        if response.status != 200 or response.headers.get_content_type() not in {
                "text/html", "text/plain", "application/xhtml+xml"}:
            raise ValueError("invalid content")
        data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("oversized")
        try:
            return data.decode("utf-8-sig")
        except UnicodeError:
            return data.decode("gb18030")


def _crawl(site, now):
    source, path, _ = SITES[site]
    base = f"https://{site}.hust.edu.cn"
    list_url = base + path
    rules = RobotFileParser()
    try:
        try:
            robots = _get(base + "/robots.txt")
        except HTTPError as exc:
            exc.close()
            if exc.code not in {404, 410}:
                raise
            robots = ""
        if "<" in robots or (robots.strip() and "user-agent:" not in robots.lower()):
            raise ValueError("unexpected robots response")
        rules.parse(robots.splitlines())
        rate = rules.request_rate(BOT)
        gap = max(1.0, rules.crawl_delay(BOT) or 0, rate.seconds / rate.requests if rate and rate.requests else 0)
        if gap > 5 or (rate and not rate.requests) or not rules.can_fetch(BOT, list_url):
            return [], f"{source} · 站点访问限制，跳过该源"
        time.sleep(gap)
        listing = _Page(_get(list_url))
        urls = {}
        for link in listing.links:
            try:
                url = urljoin(list_url, link)
            except ValueError:
                continue
            if _detail_id(site, url):
                urls[url] = None
        if not urls:
            return [], f"{source} · 列表未识别，跳过该源"
    except (OSError, ValueError, HTTPException, AssertionError):
        return [], f"{source} · 未能读取站点规则或列表，跳过该源"
    records, failed, skipped = [], 0, 0
    for url in list(urls)[:MAX_DETAILS]:
        if not rules.can_fetch(BOT, url):
            skipped += 1
            continue
        try:
            time.sleep(gap)
            items = parse_detail(url, _get(url), now)
            records.extend(items)
            if not items:
                skipped += 1
        except (OSError, ValueError, HTTPException, AssertionError):
            failed += 1
    more = max(0, len(urls) - MAX_DETAILS)
    return records, f"{source} · 提取 {len(records)}，跳过 {skipped}，读取失败 {failed}，超出上限 {more}"


def collect(now: datetime) -> tuple[list[dict], list[str]]:
    """Check at most five unique details per site. Failures never become facts."""
    records, states = [], []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for items, status in pool.map(lambda site: _crawl(site, now), SITES):
            records.extend(items)
            states.append(status)
    return records, states
