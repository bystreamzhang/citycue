"""Capture anonymous aggregate homepage counters. Builds never register a view."""
from datetime import datetime
from http.client import HTTPException
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import HTTPRedirectHandler, Request, build_opener

import catalog


FILE = Path(__file__).resolve().parents[1] / "metrics" / "traffic.json"
API = "https://busuanzi.9420.ltd/api"
HOME = "https://bystreamzhang.github.io/citycue/"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _counter(n):
    return type(n) is int and 0 <= n <= 2**53 - 1


def totals(response):
    """Do not retain identifiers, headers or other projects' totals."""
    if not isinstance(response, dict) or response.get("success") is not True:
        raise ValueError("Counter unavailable")
    data = response.get("data")
    if not isinstance(data, dict) or not all(_counter(data.get(k)) for k in ("page_pv", "page_uv")):
        raise ValueError("Missing or invalid page counters")
    return {"pv": data["page_pv"], "uv": data["page_uv"]}


def load(path=FILE):
    if not path.exists():
        return []
    rows = catalog.parse(path.read_bytes())
    if not isinstance(rows, list):
        raise ValueError("Expected an array of visit snapshots")
    prior = ""
    for row in rows:
        if not (isinstance(row, dict) and row.keys() == {"at", "pv", "uv"}
                and _counter(row["pv"]) and _counter(row["uv"])):
            raise ValueError("Invalid visit snapshot")
        at = row["at"]
        if not (isinstance(at, str) and at.endswith("+08:00")
                and datetime.fromisoformat(at).isoformat(timespec="seconds") == at and at[:10] > prior):
            raise ValueError("Expected ascending dates in Beijing time")
        prior = at[:10]
    return rows


def snapshot(path=FILE, now=None, opener=None):
    """Keep at most one successful reading per Beijing day, without synthesizing missed days."""
    rows = load(path)
    at = (now or datetime.now(catalog.CHINA)).astimezone(catalog.CHINA).isoformat(timespec="seconds")
    if rows and rows[-1]["at"][:10] >= at[:10]:
        return "already recorded today"
    request = Request(API, method="GET", headers={
        "x-bsz-referer": HOME, "Origin": "https://bystreamzhang.github.io",
        "User-Agent": "CityCue/1.0 public totals", "Accept": "application/json",
        "Cache-Control": "no-cache"})
    try:
        with (opener or build_opener(NoRedirect())).open(request, timeout=6) as reply:
            if reply.status != 200:
                return "unavailable"
            raw = reply.read(4097)
            if len(raw) > 4096:
                return "oversized response"
            counts = totals(catalog.parse(raw))
    except (OSError, ValueError, TypeError, HTTPException, RecursionError) as exc:
        return "unavailable (" + type(exc).__name__ + ")"
    if not counts["pv"]:
        return "no page views yet"

    rows.append({"at": at, **counts})
    # Keep the previous record intact if a job is interrupted during a write.
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf8", newline="\n", delete=False) as out:
        json.dump(rows, out, indent=2)
        out.write("\n")
    Path(out.name).replace(path)
    return "saved"


if __name__ == "__main__":
    print("Traffic snapshot:", snapshot())
