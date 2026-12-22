"""Optional build step. Cache public raster posters only, without transcoding."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
from ipaddress import IPv4Address
from pathlib import Path
import os
from queue import Empty, Queue
import re
import socket
import ssl
import struct
import tempfile
import threading
import time
from urllib.parse import quote, unquote, urlsplit
from urllib.robotparser import RobotFileParser
from zlib import crc32


LIMIT = 3 * 1024 * 1024
TOTAL = 30 * 1024 * 1024
TTL = 24 * 3600
DEADLINE = 45
AGENT = "CityCue"
DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
MIME = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def _require(ok):
    if not ok:
        raise ValueError("Unavailable image")


def _target(url):
    _require(isinstance(url, str) and len(url) <= 2048 and not re.search(r"[\s\\\x00-\x1f\x7f]", url))
    parsed = urlsplit(url)
    host = parsed.netloc
    _require(parsed.scheme == "https" and not parsed.fragment and DOMAIN.fullmatch(host)
             and len(host) <= 253 and not host.endswith((".local", ".localhost", ".internal", ".home", ".onion")))
    decoded = unquote(parsed.path)
    _require(decoded.startswith("/") and not decoded.startswith("//")
             and "\\" not in decoded and ".." not in decoded.split("/"))
    _require(not re.search(r"(?:^|&)(?:.*?token|key|sig|signature|auth|session|x-amz-[^&=]+)=",
                           unquote(parsed.query), re.I))
    path = parsed.path + ("?" + parsed.query if parsed.query else "")
    return host, quote(path, safe="/-_.!~*'();:@&=+$,?%")


def _resolve(host, budget):
    # Pin a single public IPv4 result for this host's robots and poster requests.
    # IPv6-only origins fall back to an illustration. No second hostname lookup.
    queue = Queue(maxsize=1)
    def lookup():
        try:
            queue.put(socket.getaddrinfo(host+".", 443, socket.AF_INET, socket.SOCK_STREAM))
        except OSError:
            queue.put([])
    threading.Thread(target=lookup, daemon=True).start()
    try:
        records = queue.get(timeout=budget.timeout())
    except Empty:
        raise TimeoutError from None
    addresses = [IPv4Address(entry[4][0]) for entry in records]
    _require(addresses and all(ip.is_global and not ip.is_multicast and not ip.is_reserved
                               and not ip.is_loopback and not ip.is_link_local for ip in addresses))
    return str(addresses[0])


class _PinnedTLS(HTTPConnection):
    default_port = 443

    def connect(self):
        # Direct connection to a validated numeric address. SNI, certificate checks
        # and the HTTP Host header still use the original public domain.
        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            raw.settimeout(self.timeout)
            raw.connect((self.address, 443))
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


class _Budget:
    def __init__(self):
        self.until = time.monotonic() + DEADLINE
        self.left = TOTAL
        self.lock = threading.Lock()

    def timeout(self):
        remaining = self.until-time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        return min(5, remaining)

    def reserve(self, amount):
        with self.lock:
            if self.left < amount:
                raise TimeoutError
            self.left -= amount

    def release(self, amount):
        with self.lock:
            self.left += amount


def _get(host, address, path, budget, robots=False):
    limit = 128 * 1024 if robots else LIMIT
    conn = _PinnedTLS(host, timeout=budget.timeout())
    conn.address = address
    with closing(conn):
        conn.request("GET", path, headers={"User-Agent":AGENT+"/1.0", "Accept-Encoding":"identity",
                     "Accept":"text/plain" if robots else ", ".join(MIME), "Connection":"close"})
        with conn.getresponse() as response:
            if robots and response.status in {404, 410}:
                return b"", "text/plain"
            if response.status in (401,403,429,503):
                raise PermissionError
            _require(response.status == 200)  # Includes a hard redirect refusal.
            mime = response.headers.get_content_type().lower()
            _require(mime == "text/plain" if robots else mime in MIME)
            _require(response.headers.get("Content-Encoding", "identity").lower() == "identity")
            _require(not re.search(r"\b(no-store|private)\b", response.headers.get("Cache-Control",""), re.I))
            length = response.getheader("Content-Length")
            _require(length is None or (length.isdecimal() and int(length) <= limit))
            chunks = bytearray()
            while len(chunks) <= limit:
                budget.timeout()
                size = min(65536, limit+1-len(chunks))
                budget.reserve(size)
                chunk = response.read1(size)
                budget.release(size-len(chunk))
                if not chunk:
                    break
                chunks.extend(chunk)
            _require(len(chunks) <= limit and (length is None or int(length) == len(chunks)))
            return bytes(chunks), mime


def _robots(raw):
    lines = raw.decode("utf-8-sig").splitlines()
    _require(not raw.strip() or any(re.match(r"^\s*user-agent\s*:", x, re.I) for x in lines))
    parser = RobotFileParser()
    parser.parse(lines)
    delay = max(1, parser.crawl_delay(AGENT) or 0)
    rate = parser.request_rate(AGENT)
    if rate:
        delay = max(delay, rate.seconds / rate.requests)
    # robotparser does not handle wildcard path rules or fractional delays.
    # Conservatively block the matching prefix if a rule cannot be interpreted.
    blocked = []
    for line in lines:
        key, _, value = line.split("#",1)[0].partition(":")
        value = value.strip()
        if key.strip().lower() == "disallow" and ("*" in value or "$" in value):
            blocked.append(value.split("*",1)[0].rstrip("$"))
        if key.strip().lower() == "crawl-delay":
            _require(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value))
            delay = max(delay, float(value))
    _require(delay <= 5)
    return lambda path: parser.can_fetch(AGENT, path) and not unquote(path).startswith(tuple(blocked)), delay


def _size(w, h):
    _require(0 < w <= 12000 and 0 < h <= 12000 and w*h <= 36_000_000)


def _image(raw):
    """Check container signatures, dimensions and boundaries, not URL suffixes."""
    _require(24 <= len(raw) <= LIMIT)
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        pos, pixels = 8, False
        for _ in range(4096):
            size, tag = struct.unpack_from(">I4s", raw, pos)
            end = pos + 8 + size
            _require(end+4 <= len(raw) and crc32(raw[pos+4:end]) == struct.unpack_from(">I",raw,end)[0])
            if pos == 8:
                _require(tag == b"IHDR" and size == 13)
                _size(*struct.unpack_from(">II", raw, 16))
            if tag == b"IDAT" and size:
                pixels = True
            if tag == b"IEND":
                _require(pixels and size == 0 and end+4 == len(raw))
                return "png"
            pos = end+4
    elif raw.startswith(b"\xff\xd8\xff") and raw.endswith(b"\xff\xd9"):
        pos, frame = 2, False
        for _ in range(2048):
            marker, tag, size = struct.unpack_from(">BBH",raw,pos)
            _require(marker == 255 and size >= 2 and pos+size+2 < len(raw)-2)
            if tag in {0xc0,0xc1,0xc2,0xc3}:
                _require(size >= 8)
                _size(*struct.unpack_from(">HH", raw, pos+5))
                frame = True
            if tag == 0xda:
                _require(frame and size >= 6)
                return "jpg"
            pos += size+2
    elif raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        _require(int.from_bytes(raw[4:8], "little")+8 == len(raw))
        pos = 12
        for _ in range(256):
            tag, size = struct.unpack_from("<4sI",raw,pos)
            pos += 8
            _require(pos+size <= len(raw))
            if tag == b"VP8 ":
                _require(size > 10 and raw[pos+3:pos+6] == b"\x9d\x01\x2a")
                _size(*(v & 16383 for v in struct.unpack_from("<HH", raw, pos+6)))
                return "webp"
            if tag == b"VP8L":
                _require(size > 5 and raw[pos] == 47)
                bits = struct.unpack_from("<I",raw,pos+1)[0]
                _size(1+(bits & 16383), 1+((bits>>14) & 16383))
                return "webp"
            pos += size + size%2
    raise ValueError("Unsupported image")


def _save(file, raw):
    file.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=file.parent,delete=False) as temp:
        temp.write(raw)
    try:
        os.replace(temp.name,file)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def _cached(file):
    try:
        stat = file.stat()
        if not file.is_symlink() and 0 <= time.time()-stat.st_mtime < TTL and stat.st_size <= LIMIT:
            raw = file.read_bytes()
            return raw, _image(raw)
    except (OSError, ValueError, struct.error):
        pass
    return None


def _host(group, budget):
    """Serialize all network access to an origin, including its robots request."""
    host, paths = group
    fetched = []
    try:
        budget.timeout()
        address = _resolve(host, budget)
        raw, _ = _get(host, address, "/robots.txt", budget, robots=True)
        allowed, delay = _robots(raw)
        for url, path in paths[:12]:
            if not allowed(path):
                continue
            if time.monotonic()+delay >= budget.until:
                break
            time.sleep(delay)
            try:
                raw, mime = _get(host, address, path, budget)
                ext = _image(raw)
            except (ValueError, struct.error):
                continue
            if MIME[mime] == ext:
                fetched.append((url, raw, ext))
    except Exception:
        # Stop a blocked, failing or unreachable origin. Never return error bodies.
        pass
    return fetched


def prepare(data, dest, cache_dir):
    """Enrich the in-memory public payload only. All failures use existing fallbacks."""
    requests, hosts = {}, {}
    for city in data["cities"]:
        for event in city["events"]:
            poster = event.get("poster")
            if poster:
                poster.pop("local", None)
                requests.setdefault(poster["url"], []).append(poster)
    summary = dict(requested=len(requests), hits=0, downloaded=0, failed=len(requests), bytes=0)
    output, cache = Path(dest)/"posters", Path(cache_dir)
    if not requests or output.is_symlink() or cache.is_symlink():
        return summary

    def emit(url, raw, ext, hit):
        if summary["bytes"] + len(raw) > TOTAL:
            return
        name = sha256(raw).hexdigest()+"."+ext
        try:
            _save(output/name, raw)
        except OSError:
            return
        for poster in requests[url]:
            poster["local"] = "./posters/"+name
        summary["hits" if hit else "downloaded"] += 1
        summary["bytes"] += len(raw)
        summary["failed"] -= 1
        if not hit:
            try:
                _save(cache/sha256(url.encode()).hexdigest(), raw)
            except OSError:
                pass

    for url in list(requests)[:64]:
        try:
            host, path = _target(url)
        except ValueError:
            continue
        found = _cached(cache/sha256(url.encode()).hexdigest())
        if found:
            emit(url, *found, True)
        else:
            hosts.setdefault(host, []).append((url, path))
    if hosts:
        budget = _Budget()
        with ThreadPoolExecutor(max_workers=4) as pool:
            for records in pool.map(lambda group: _host(group, budget), hosts.items()):
                for url, raw, ext in records:
                    emit(url,raw,ext,False)
    return summary
