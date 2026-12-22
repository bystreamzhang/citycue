"""Count distinct time-limited public programs in a rolling Beijing window."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from urllib.parse import urlsplit
import re
import unicodedata

# Ordered for deterministic daily rotation. Unmapped topics still count.
TOPICS = ("电影", "市集", "阅读讲座", "手作", "运动", "户外", "展览", "演出", "休闲")
FIELDS = {"programs", "free", "weekend", "priced", "topics"}


def campus(event):
    host = urlsplit(event["url"]).hostname or ""
    return ("校园" in event["tags"] or event["kind"] == "招聘"
            or host == "hust.edu.cn" or host.endswith(".hust.edu.cn"))


def topic(event):
    """One primary category per program, even for multi-tag events."""
    if campus(event):
        return "校园"
    kind = event["kind"]
    tags = set(event["tags"]) | {kind}
    if kind in ("市集", "展览", "演出"):
        return kind
    if tags & {"电影", "放映", "观影"}:
        return "电影"
    if tags & {"手作", "手工", "工作坊"}:
        return "手作"
    if tags & {"阅读", "讲座", "读书会", "读书"}:
        return "阅读讲座"
    if tags & {"体育", "运动", "跑步", "比赛", "赛事", "健身"}:
        return "运动"
    if "户外" in tags:
        return "户外"
    return "休闲"


def program(event):
    """Keep venues distinct. Remove only explicit time-slot suffixes."""
    def norm(s):
        return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s).casefold())
    title = re.sub(r"\s*[·|｜]\s*(?:跨年夜|(?:元旦)?[早午晚日夜]场)\s*$", "", event["title"])
    return norm(title), norm(event["place"])


def days_in_window(event, now):
    """Return relevant weekdays. One overnight performance has one showtime."""
    start, end = event["start"], event.get("end") or event["start"]
    if len(start) > 10 and not event.get("daily"):
        clock = now.isoformat()[:16]
        if (end <= clock if event.get("end") else start < clock):
            return set()
        start_day = datetime.fromisoformat(start).date()
        return {start_day.weekday()} if 0 <= (start_day - now.date()).days < 14 else set()
    days = set()
    for i in range(14):
        day = now.date() + timedelta(days=i)
        if not start[:10] <= day.isoformat() <= end[:10] or day.weekday() in event.get("closed", ()):
            continue
        if i == 0 and event.get("daily") and now.strftime("%H:%M") >= end[11:]:
            continue
        days.add(day.weekday())
    return days


def profile(events, now):
    groups = defaultdict(list)
    weekends = set()
    for event in events:
        if event.get("permanent") or event.get("deadline") or campus(event):
            continue
        days = days_in_window(event, now)
        if days:
            key = program(event)
            groups[key].append(event)
            if days & {5, 6}:
                weekends.add(key)
    counts = Counter(topic(min(items, key=lambda e: (e["start"], e["id"]))) for items in groups.values())
    return dict(programs=len(groups), free=sum(any(e.get("price") == 0 for e in group) for group in groups.values()),
                priced=sum(any(e.get("price") is not None for e in group) for group in groups.values()),
                weekend=len(weekends), topics=dict(sorted(counts.items())))


def explore(summary, day):
    """Give two slots to gaps and one to a rotating beat, even in large cities."""
    shift = day.toordinal() % len(TOPICS)
    rotated = TOPICS[shift:] + TOPICS[:shift]
    ranked = sorted(rotated, key=lambda key: summary["topics"].get(key, 0))
    return ranked[:2] + [next(t for t in rotated if t not in ranked[:2])]


def valid(summary, maximum):
    def count(n):
        return type(n) is int and 0 <= n <= maximum
    if not isinstance(summary, dict) or summary.keys() != FIELDS:
        return False
    topics = summary["topics"]
    return (all(count(summary[k]) for k in FIELDS - {"topics"})
            and summary["free"] <= summary["priced"] <= summary["programs"]
            and summary["weekend"] <= summary["programs"]
            and isinstance(topics, dict) and topics.keys() <= set(TOPICS)
            and all(count(n) and n > 0 for n in topics.values())
            and sum(topics.values()) == summary["programs"])
