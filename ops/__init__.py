"""Small, append-only, public measurements for CityCue content runs."""
from datetime import datetime, timedelta, date
from decimal import Decimal, ROUND_HALF_UP
import json
import math
import subprocess
from pathlib import Path
import re
from urllib.parse import urlsplit

import catalog
from . import diversity


ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "metrics" / "runs"
PENDING = ROOT / "data" / "ops"
SCOPES = ("agent", "manual", "ci")
FAILURES = ("source", "validation", "timeout", "access", "other")
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9_-]{0,79}")


def now():
    return datetime.now(catalog.CHINA).isoformat(timespec="milliseconds")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def path_for(folder, ident):
    check(isinstance(ident, str) and IDENTIFIER.fullmatch(ident), "批次编号只能用小写字母、数字、下划线和短横线")
    return folder / (ident + ".json")


def write_once(destination, payload):
    """Exclusive create prevents silent replacement, including concurrent writers."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with destination.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)


def begin(ident, scope="agent", before=None):
    check(scope in SCOPES, "批次类型错误")
    check(not path_for(RUNS, ident).exists(), "该批次已有结果")
    state = dict(id=ident, started_at=now(), scope=scope,
                 before=catalog.load(before or catalog.ROOT)["cities"])
    write_once(path_for(PENDING, ident), state)
    return {k: state[k] for k in ("id", "started_at", "scope")}


def load_runs(limit=90):
    records = []
    for path in RUNS.glob("*.json"):
        check(not path.is_symlink(), "指标不允许符号链接")
        record = catalog.parse(path.read_bytes())
        validate(record)
        check(path.stem == record["id"], "文件名和批次编号不符")
        records.append(record)
    records.sort(key=lambda row: (row["finished_at"], row["id"]), reverse=True)
    return records[:limit]


FIELDS = ("added", "changed", "removed", "rechecked")
COVERAGE = ("events", "active", "upcoming_14d", "hosts", "kinds",
            "fresh_7d", "geo", "poster", "reviews", "priced")
USAGE = ("model", "input_tokens", "cached_tokens", "output_tokens", "total_tokens",
         "rate_per_million")


def _timestamp(value):
    stamp = datetime.fromisoformat(value)
    check(stamp.utcoffset() == timedelta(hours=8), "须使用北京时间")
    return stamp


def _beijing(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    check(isinstance(value, datetime) and value.utcoffset() is not None, "开始和结束时间必须包含时区")
    return value.astimezone(catalog.CHINA).isoformat(timespec="milliseconds")


def _live(event, at):
    """Drop ended sessions and exhibits with no remaining open dates."""
    if event.get("permanent") or event["start"][:10] > at[:10]:
        return True
    return bool(diversity.days_in_window(event, datetime.fromisoformat(at)))


def _coverage(rows, at):
    active = [e for e in rows if _live(e, at)]
    day = date.fromisoformat(at[:10])
    deadline = (day + timedelta(days=13)).isoformat()
    fresh = (day - timedelta(days=6)).isoformat()
    return dict(
        events=len(rows), active=len(active),
        upcoming_14d=sum(e["start"][:10] <= deadline for e in active),
        hosts=len({urlsplit(e["url"]).hostname for e in active}),
        kinds=len({e["kind"] for e in active}),
        fresh_7d=sum(fresh <= e["checked"] <= at[:10] for e in active),
        geo=sum(bool(e.get("geo")) for e in active),
        poster=sum(bool(e.get("poster")) for e in active),
        reviews=sum(bool(e.get("reviews")) for e in active),
        priced=sum(e.get("price") is not None for e in active))


def _facts(e):
    return {key: sorted(val) if key in {"tags", "closed"} else val
            for key, val in e.items() if key != "checked"}


def measure(before, after, at):
    """Stable per-city IDs. Rechecking an unchanged item is not an edit."""
    old = {city["id"]: city for city in before}
    new = {city["id"]: city for city in after}
    details = {}
    for slug in sorted(old.keys() | new.keys()):
        left = {e["id"]: e for e in old.get(slug, {}).get("events", [])}
        right = {e["id"]: e for e in new.get(slug, {}).get("events", [])}
        shared = left.keys() & right.keys()
        revised = {key for key in shared if _facts(left[key]) != _facts(right[key])}
        details[slug] = dict(
            name=(new.get(slug) or old[slug])["name"], added=len(right.keys()-left.keys()),
            changed=len(revised), removed=len(left.keys()-right.keys()),
            rechecked=sum(right[key]["checked"] > left[key]["checked"] for key in shared-revised),
            **_coverage(list(right.values()), at))
    totals = _coverage([event for city in after for event in city["events"]], at)
    totals.update({k: sum(row[k] for row in details.values()) for k in FIELDS})
    return details, totals


def _count(value):
    return type(value) is int and 0 <= value <= 10**12


def usage_info(raw):
    """Process only the explicitly provided aggregate usage of this one run."""
    check(isinstance(raw, dict) and raw.keys() <= set(USAGE), "仅接受公开用量字段")
    result = {key: raw.get(key) for key in USAGE}
    model = result["model"]
    check(model is None or (isinstance(model, str) and
          re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,59}", model)
          and not model.lower().startswith(("sk-", "ghp_", "github_pat_"))),
          "模型名称仅填写公开型号")
    i, c, o, total = [result[k] for k in USAGE[1:5]]
    check(all(x is None or _count(x) for x in (i, c, o, total)), "用量应为非负整数")
    check(c is None or (i is not None and c <= i), "缓存须包含在输入量内")
    if i is not None and o is not None:
        check(total is None or total == i + o, "总量和输入输出用量不一致")
        result["total_tokens"] = i + o
    elif total is not None:
        check(total >= max(i or 0, o or 0), "已知用量超出总量")
    result["estimated_usd"] = None
    rate = result["rate_per_million"]
    if rate is not None:
        check(isinstance(rate, dict) and set(rate) == {"input", "cached", "output"}
              and all(type(x) in (float, int) and 0 <= x <= 100000 and math.isfinite(x)
                      for x in rate.values()), "须提供三项非负的每百万 token 美元参考单价")
        if i is not None and o is not None and (c is not None or rate["input"] == rate["cached"]):
            cached = c or 0
            subtotal = sum(Decimal(str(rate[k])) * n for k, n in
                           (("input", i-cached), ("cached", cached), ("output", o)))
            result["estimated_usd"] = float((subtotal / 1_000_000).quantize(
                Decimal("0.000000001"), rounding=ROUND_HALF_UP))
    return result


def validate(row):
    check(isinstance(row, dict) and row.keys() - {"context", "mix"} == set(USAGE) | {
        "id", "status", "scope", "failure", "started_at", "finished_at", "duration_s",
        "totals", "cities", "estimated_usd"}, "指标字段不完整或有多余字段")
    if "context" in row:
        ctx = row["context"]
        check(isinstance(ctx, dict) and set(ctx) == {"brief_bytes", "full_bytes", "brief_tokens",
              "full_tokens", "encoding"}, "输入对比字段不符")
        for key in ("brief", "full"):
            size, tokens = ctx[key+"_bytes"], ctx[key+"_tokens"]
            check(_count(size) and size > 0 and ((ctx["encoding"] is None and tokens is None) or
                  (ctx["encoding"] == "o200k_base" and _count(tokens) and 0 < tokens <= size)),
                  "输入对比计数有误")
    path_for(RUNS, row["id"])
    check(row["scope"] in SCOPES, "批次类型错误")
    at = _timestamp(row["finished_at"])
    if row["started_at"] is None:
        check(row["duration_s"] is None, "没有开始时间，不能填写耗时")
    else:
        seconds = (at - _timestamp(row["started_at"])).total_seconds()
        check(seconds >= 0 and row["duration_s"] == round(seconds, 3), "耗时不符")
    usage = usage_info({key: row[key] for key in USAGE})
    check(all(row[key] == val for key, val in usage.items()), "用量估算不符")
    cities, totals = row["cities"], row["totals"]
    check(isinstance(cities, dict) and cities, "城市指标缺失")
    for key, item in [*cities.items(), (None, totals)]:
        check(isinstance(item, dict) and item.keys() == set(FIELDS+COVERAGE) |
              ({"name"} if key else set()), "指标名称不符")
        if key is not None:
            check(catalog.SLUG.fullmatch(key) and isinstance(item["name"], str)
                  and re.fullmatch(r"[\w ・·-]{1,40}", item["name"]), "城市标识无效")
        check(all(_count(item[k]) for k in FIELDS+COVERAGE), "计数值无效")
        check(item["events"] >= item["active"] >= max(item[k] for k in COVERAGE[2:]),
              "覆盖指标超出有效活动数")
        check(item["added"] + item["changed"] + item["rechecked"] <= item["events"],
              "变更指标超出目录总量")
    if "mix" in row:
        mix = row["mix"]
        check(isinstance(mix, dict) and mix.keys() == cities.keys(), "缺少分城项目统计")
        for slug, item in mix.items():
            stats = cities[slug]
            check(isinstance(item, dict) and item.keys() == {"before", "after"}
                  and diversity.valid(item["before"], stats["events"] - stats["added"] + stats["removed"])
                  and diversity.valid(item["after"], stats["upcoming_14d"]), "项目分布不符")
            if row["status"] == "failed":
                check(item["before"] == item["after"], "失败批次不得改变项目分布")
    for key in FIELDS+COVERAGE:
        values = [item[key] for item in cities.values()]
        if key in ("hosts", "kinds"):
            check(max(values) <= totals[key] <= sum(values), "跨城去重数不符")
        else:
            check(totals[key] == sum(values), "跨城总数不符")
    changed = any(totals[key] for key in FIELDS)
    if row["status"] == "failed":
        check(row["failure"] in FAILURES and not changed, "失败批次不能计入更新成果")
    else:
        check(row["failure"] is None and row["status"] == ("success" if changed else "unchanged"),
              "更新状态不符")


def _record(state, after, failure=None, usage=None, finished_at=None):
    end = _beijing(finished_at) if finished_at is not None else now()
    start = state["started_at"]
    duration = round((_timestamp(end)-_timestamp(start)).total_seconds(), 3) if start else None
    current = state["before"] if failure else after
    cities, totals = measure(state["before"], current, end)
    status = "failed" if failure else "success" if any(totals[k] for k in FIELDS) else "unchanged"
    row = dict(id=state["id"], scope=state["scope"], started_at=start, finished_at=end,
               duration_s=duration, status=status, failure=failure, cities=cities,
               totals=totals, **usage_info({} if usage is None else usage))
    at = _timestamp(end)
    row["mix"] = {slug: {} for slug in cities}
    for label, contents in [("before", state["before"]), ("after", current)]:
        events = {c["id"]: c["events"] for c in contents}
        for slug in cities:
            row["mix"][slug][label] = diversity.profile(events.get(slug, []), at)
    if state.get("context") is not None:
        row["context"] = state["context"]
    validate(row)
    write_once(path_for(RUNS, row["id"]), row)
    return row


def record_run(before, after, run_id, started_at=None, finished_at=None,
               status=None, usage=None, scope="agent", failure=None, context=None):
    """Project a pair of validated catalogues into a single immutable run file."""
    path_for(RUNS, run_id)
    check(status in (None, "failed", "success", "unchanged"), "无效状态")
    check(failure is None or status == "failed", "失败原因仅适用于失败批次")
    if status == "failed":
        failure = failure or "other"
    state = dict(id=run_id, scope=scope, context=context, before=catalog.load(Path(before))["cities"],
                 started_at=None if started_at is None else _beijing(started_at))
    try:
        current = None if failure else catalog.load(Path(after))["cities"]
    except (OSError, ValueError, TypeError, KeyError):
        _record(state, None, "validation", usage, finished_at)
        raise
    return _record(state, current, failure, usage, finished_at)


def read_codex_usage(path, model=None, rate_per_million=None):
    """Only read aggregate counters from a single run's JSONL; never return events."""
    counters = {"input_tokens": 0, "cached_tokens": 0, "output_tokens": 0}
    completed, started, failed = 0, 0, False
    with Path(path).open(encoding="utf-8-sig") as stream:
        for index, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except ValueError:
                raise ValueError(f"第 {index} 行不是有效 JSON，拒绝汇总") from None
            check(isinstance(event, dict), "需提供 JSONL 事件对象")
            kind = event.get("type")
            if kind == "turn.started":
                started += 1
            if kind == "turn.failed":
                failed = True
            if kind != "turn.completed":
                continue
            completed += 1
            source = event.get("usage") or {}
            check(isinstance(source, dict), "turn.completed 的 usage 无效")
            part = usage_info(dict(input_tokens=source.get("input_tokens"),
                                   cached_tokens=source.get("cached_input_tokens"),
                                   output_tokens=source.get("output_tokens")))
            for key in counters:
                if part[key] is None:
                    counters[key] = None
                elif counters[key] is not None:
                    counters[key] += part[key]
    # Partial streams must not masquerade as the total usage of the job.
    if not completed or failed or (started and started != completed):
        counters = {}
    usage = usage_info(dict(**counters, model=model, rate_per_million=rate_per_million))
    return {key: usage[key] for key in USAGE}


def finish(ident, failed=None, usage=None, codex_jsonl=None, model=None, rates=None):
    path = path_for(PENDING, ident)
    state = catalog.parse(path.read_bytes())
    check(state["id"] == ident, "批次编号不符")
    check(not (usage and codex_jsonl), "请只提供一种用量输入")
    if codex_jsonl:
        raw = read_codex_usage(codex_jsonl, model,
                               catalog.parse(Path(rates).read_bytes()) if rates else None)
    else:
        check(not rates and not model, "--rates 与 --model 配合 --codex-jsonl 使用")
        raw = None if usage is None else catalog.parse(Path(usage).read_bytes())
    try:
        after = None if failed else catalog.load()["cities"]
    except (OSError, ValueError, TypeError, KeyError):
        _record(state, None, "validation", raw)
        path.unlink()
        raise
    result = _record(state, after, failed, raw)
    path.unlink()
    return result


def _git_cities(revision):
    check(isinstance(revision, str) and re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", revision),
          "需提供完整 Git SHA")
    if not revision.strip("0"):
        return []

    def git(*args):
        result = subprocess.run(["git", *args], cwd=ROOT, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=30)
        check(result.returncode == 0, "读取基线失败，请检查 SHA 和 fetch-depth")
        return result.stdout

    names = git("ls-tree", "-r", "--name-only", revision, "--", "content").decode().splitlines()
    cities = []
    for name in names:
        if re.fullmatch(r"content/[a-z][a-z0-9-]{0,39}/city\.json", name):
            raw = catalog.parse(git("show", revision + ":" + name))
            cities.append(catalog.validate(raw, name.split("/")[1]))
    return cities


def backfill(ident, base=None, before=None):
    check(bool(base) != bool(before), "请选择一个基线")
    old = _git_cities(base) if base else catalog.load(before)["cities"]
    state = dict(id=ident, scope="ci", before=old, started_at=None)
    return _record(state, catalog.load()["cities"])
