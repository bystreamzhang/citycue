"""Maintenance-only catalogue refresh. Never reads a viewer's profile."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
import json
import os
from pathlib import Path
import re
import tempfile

from . import (CHINA, ROOT, FILM, PERMIT, SLUG, blocked, event, identifier,
               parse, session, validate, city, gov, jobs, library_feed, sources)


def gather(data, now):
    """The adapter registry is code. A submitted city or URL cannot add a crawler."""
    if data["id"] != "wuhan":
        raise ValueError("尚未配置该城市的采集器，可用 --import-file 导入已核对的资料")
    permits = set()
    tools = {
        "文娱": city.collect,
        "省图": lambda t: library_feed.collect(t, known=data["events"]),
        "演出": lambda t: gov.collect(t, permits),
        "校园": sources.collect,
        "就业": jobs.collect,
    }
    events, logs, cancelled = [], [], {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        tasks = {name: pool.submit(fn, now) for name, fn in tools.items()}
        for name, task in tasks.items():
            try:
                rows, info = task.result()
            except Exception as exc:
                logs.append(f"{name} · 采集失败（{type(exc).__name__}），保留旧内容")
                if name == "演出":
                    permits.clear()
                continue
            logs.extend(info)
            for row in rows:
                if isinstance(row, dict) and row.get("revoked"):
                    ident, title = row.get("id"), row.get("title")
                    if (name == "省图" and isinstance(ident, str) and FILM.fullmatch(ident)
                            and isinstance(title, str) and title):
                        cancelled.setdefault(ident, []).append(title)
                    continue
                events.append(row)
    return events, permits, cancelled, logs


def patch_to_rows(patch):
    if (not isinstance(patch, dict) or patch.keys() - {"events", "withdrawn"}
            or any(not isinstance(v, list) for v in patch.values())):
        raise ValueError("补丁仅接受 events 和 withdrawn 两个数组")
    withdrawn = [identifier(key) for key in patch.get("withdrawn", [])]
    rows = patch.get("events", [])
    if len(withdrawn) != len(set(withdrawn)) or not (withdrawn or rows):
        raise ValueError("撤销列表重复或补丁为空")
    return rows, set(withdrawn), {}, []


def _auto_merge(prev, row):
    """Preserve a curated ticket for the same permit, or a richer campus description."""
    if not prev:
        return row
    if PERMIT.fullmatch(row["id"]) and prev["url"] != row["url"]:
        same = prev["start"].startswith(row["start"]) and (
            not row["end"] or not prev["end"] or row["end"] == prev["end"])
        def place(text):
            return re.sub(r"\s+", "", text).removeprefix("武汉市")
        site = place(prev["place"])
        if same and place(row["place"]) in {site, site+"主舞台", site+"小舞台"}:
            # The permit alone cannot reverify another source's price or ticket time.
            return prev
    if row["kind"] in {"招聘", "比赛", "讲座"} and row["url"] == prev["url"]:
        row["tags"] = list(dict.fromkeys(prev["tags"] + row["tags"]))
        for key in ("extra", "team_min", "team_max"):
            if prev.get(key):
                row[key] = prev[key]
        if row["place"] == "提交方式见原文":
            row["place"] = prev["place"]
        if prev["warning"] and not row["warning"]:
            row["warning"] = prev["warning"]
    if row["place"] == prev["place"] and prev.get("geo"):
        row.setdefault("geo",prev["geo"])
    if row["title"] == prev["title"] and row["place"] == prev["place"]:
        for key in ("poster","reviews"):
            if key in prev:
                row.setdefault(key,prev[key])
    return row


def merge(data, incoming, now, *, manual=False):
    """Manual input is all-or-nothing. Ignore malformed individual crawler rows."""
    day = now.astimezone(CHINA).date().isoformat()
    rows, withdrawals, cancelled, logs = incoming
    old = {v["id"]: v for v in data["events"]}
    films = deepcopy(data["cancelled_films"])
    for eid, titles in cancelled.items():
        films[eid] = sorted(set(films.get(eid, [])) | set(titles))
    blocked_ids = set(data["withdrawn"]) | withdrawals
    kept = {eid: row for eid, row in old.items() if not blocked(row, blocked_ids, films)}
    result = dict(kept)
    positions = {session(row): eid for eid, row in kept.items()}
    seen = set()
    accepted = len(withdrawals) + len(cancelled)
    for i, raw in enumerate(rows, 1):
        try:
            if not isinstance(raw, dict):
                raise ValueError("活动格式异常")
            prepared = raw if manual else dict(raw, checked=day)
            row = event(prepared, data["hosts"], day)
            eid = row["id"]
            if eid in seen or blocked(row, blocked_ids, films):
                raise ValueError("编号重复或已撤销")
            prev = kept.get(eid)
            if prev and row["checked"] < prev["checked"]:
                raise ValueError("提交的核实日期早于现有记录")
            if not manual:
                row = event(_auto_merge(prev, row), data["hosts"], day)
                if eid.startswith("bdb-") and any(
                    row["url"] == prior["url"] and prior["start"].startswith(row["start"])
                    and not prior["id"].startswith("bdb-") for prior in kept.values()
                ):
                    raise ValueError("已收录相同原文与日期的人工条目")
            key = session(row)
            if positions.get(key, eid) != eid:
                raise ValueError("已有相同标题、时间和地点的场次")
        except (ValueError, TypeError) as exc:
            if manual:
                raise ValueError(f"补丁第 {i} 项 · {exc}") from exc
            logs.append(f"跳过采集结果第 {i} 项 · {exc}")
            continue
        if prev:
            positions.pop(session(prev), None)
        positions[key] = eid
        result[eid] = row
        seen.add(eid)
        accepted += 1
    report = dict(accepted=accepted, added=len(result.keys()-old.keys()),
                  changed=sum(old[k] != result[k] for k in result.keys() & old.keys()),
                  removed=len(old.keys()-result.keys()), sources=logs)
    if old == result and set(data["withdrawn"]) == blocked_ids and data["cancelled_films"] == films:
        return data, report
    out = dict(data, updated=day, events=sorted(result.values(), key=lambda e: (e["start"], e["id"])),
               withdrawn=sorted(blocked_ids), cancelled_films=films)
    return validate(out, data["id"]), report


def _write(file, before, result):
    raw = (json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()
    with tempfile.NamedTemporaryFile(dir=file.parent, delete=False) as tmp:
        path = Path(tmp.name)
        try:
            tmp.write(raw)
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            tmp.close()
            path.unlink(missing_ok=True)
            raise
    try:
        if file.read_bytes() != before:
            raise ValueError("城市文件已被修改，请合并后重试")
        os.replace(path, file)
    finally:
        path.unlink(missing_ok=True)


def refresh(slug, *, patch=None, root=ROOT, dry_run=False, now=None):
    if not SLUG.fullmatch(slug):
        raise ValueError("城市编号无效")
    file = Path(root) / slug / "city.json"
    if file.is_symlink() or file.parent.is_symlink() or not file.is_file():
        raise ValueError("城市文件不存在或使用了符号链接")
    before = file.read_bytes()
    data = validate(parse(before), slug)
    now = now or datetime.now(CHINA)
    batch = gather(data, now) if patch is None else patch_to_rows(parse(Path(patch).read_bytes()))
    result, report = merge(data, batch, now, manual=patch is not None)
    changed = data != result
    if changed and not dry_run:
        _write(file, before, result)
    return dict(city=slug, updated=result["updated"], dry_run=dry_run, modified=changed,
                written=changed and not dry_run, **report)
