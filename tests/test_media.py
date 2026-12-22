"""Exercise the optional poster build with local, synthetic HTTP responses only."""
from base64 import b64decode
from email.message import Message
from io import BytesIO
import os
from pathlib import Path
import struct
import tempfile
import time
import unittest
from unittest.mock import patch

import media_cache as media


PNG = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
WEBP = b64decode("UklGRiIAAABXRUJQVlA4IBYAAAAwAQCdASoBAAEADsD+JaQAA3AAAAAA")
ROOT = "https://images.example.org/"
ROBOTS = b"User-agent: *\nDisallow: /blocked/\n"


class Reply(BytesIO):
    def __init__(self, status=200, body=PNG, mime="image/png", **headers):
        super().__init__(body)
        self.status = status
        self.headers = Message()
        self.headers["Content-Type"] = mime
        for key, value in headers.items():
            self.headers[key.replace("_", "-")] = str(value)

    def getheader(self, key):
        return self.headers.get(key)


def payload(*urls):
    posters = [{"url":url, "source":ROOT, "credit":"示例"} for url in urls]
    return {"cities":[{"events":[{"poster":p} for p in posters]+[{}]}]}, posters


class Posters(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name)/"dist"
        self.cache = Path(tmp.name)/"cache"

    def test_raster_containers(self):
        self.assertEqual(media._image(PNG), "png")
        self.assertEqual(media._image(WEBP), "webp")
        for raw in [b"<svg><script>oops</script></svg>", PNG[:40], PNG+b"trailing",
                    WEBP[:-1], b"\xff\xd8\xff"+b" " * 100+b"\xff\xd9"]:
            with self.assertRaises((ValueError, struct.error)):
                media._image(raw)

    def test_public_domain_only(self):
        for url in ["file:///tmp/a", "http://site.org/a", "https://a.local/i",
                    "https://127.0.0.1/a", "https://[::1]/i", "https://name:pwd@a.org/i",
                    "https://a.org:8080/a", ROOT+"i?token=abc", ROOT+"%2e%2e/secret"]:
            with self.assertRaises(ValueError):
                media._target(url)
        for ip in ("127.0.0.1","169.254.169.254","10.0.0.23","224.0.0.2","100.64.1.1"):
            records = [(2, 1, 6, "", ("8.8.8.8",443)), (2,1,6,"",(ip,443))]
            with patch.object(media.socket,"getaddrinfo",return_value=records):
                with self.assertRaises(ValueError):
                    media._resolve("images.example.org",media._Budget())

    def test_tls_dns_pin(self):
        conn = media._PinnedTLS("images.example.org",timeout=1)
        conn.address = "8.8.8.8"
        with patch.object(media.socket,"socket") as sock, patch.object(media.ssl,"create_default_context") as tls:
            conn.connect()
            sock.return_value.connect.assert_called_once_with(("8.8.8.8",443))
            tls.return_value.wrap_socket.assert_called_once_with(sock.return_value, server_hostname=conn.host)

    def test_rules_and_delay(self):
        allowed, delay = media._robots(ROBOTS+b"Request-rate: 2/6\n")
        self.assertFalse(allowed("/blocked/test"))
        self.assertTrue(allowed("/public/x"))
        self.assertEqual(delay, 3)
        for raw in (b"<html>no</html>", ROBOTS+b"Crawl-delay: 20"):
            with self.assertRaises(ValueError):
                media._robots(raw)
        allowed, _ = media._robots(b"User-agent: *\nDisallow: /private/*")
        self.assertFalse(allowed("/private/x.jpg"))

    def test_no_redirect_and_bounded_response(self):
        def get():
            return media._get("images.example.org","8.8.8.8","/image",media._Budget())
        for response in (Reply(302,Location="https://other.example.org"), Reply(429),
                         Reply(mime="image/svg+xml"), Reply(Content_Length=media.LIMIT+1),
                         Reply(Content_Encoding="gzip"), Reply(Cache_Control="private"),
                         Reply(Content_Length=1),Reply(body=b"x"*(media.LIMIT+1))):
            with patch.object(media,"_PinnedTLS") as tls:
                tls.return_value.getresponse.return_value=response
                with self.assertRaises((ValueError, PermissionError)):
                    get()
                self.assertEqual(tls.return_value.request.call_count,1)
        with patch.object(media,"_PinnedTLS") as tls:
            tls.return_value.getresponse.return_value=Reply()
            self.assertEqual(get(), (PNG,"image/png"))

    @patch.object(media.time, "sleep")
    @patch.object(media, "_resolve", return_value="8.8.8.8")
    @patch.object(media, "_get", side_effect=[(ROBOTS,"text/plain"),(PNG,"image/png")])
    def test_reuse_and_expiry(self, get, dns, sleep):
        content, posters = payload(ROOT+"a.jpg",ROOT+"a.jpg",ROOT+"blocked/i.jpg")
        summary = media.prepare(content,self.dest,self.cache)
        self.assertEqual(summary,dict(requested=2,hits=0,downloaded=1,failed=1,bytes=len(PNG)))
        self.assertEqual(posters[0]["local"],posters[1]["local"])
        self.assertEqual((self.dest/posters[0]["local"]).read_bytes(),PNG)
        self.assertNotIn("local",posters[2])
        self.assertEqual(dns.call_count,1)
        self.assertEqual(get.call_count,2)
        sleep.assert_called_once_with(1)
        content, posters = payload(ROOT+"a.jpg")
        self.assertEqual(media.prepare(content,self.dest,self.cache)["hits"],1)
        self.assertEqual(get.call_count,2)
        past = time.time()-media.TTL-5
        os.utime(next(self.cache.iterdir()),(past,past))
        get.side_effect = TimeoutError
        self.assertEqual(media.prepare(content,self.dest,self.cache)["failed"],1)
        self.assertNotIn("local",posters[0])

    @patch.object(media.time, "sleep")
    @patch.object(media, "_resolve", return_value="8.8.8.8")
    def test_disabled_robots_or_invalid_body(self,dns,sleep):
        for sequence in ([PermissionError()], [(b"User-agent: *\nDisallow: /","text/plain")],
                         [(ROBOTS,"text/plain"),(PNG,"image/webp")],
                         [(ROBOTS,"text/plain"),(b"<html>","image/png")]):
            with patch.object(media,"_get",side_effect=sequence):
                content, posters=payload(ROOT+"a.jpg")
                summary=media.prepare(content,self.dest,self.cache)
                self.assertEqual(summary["failed"],1)
                self.assertNotIn("local",posters[0])

    def test_budget(self):
        budget = media._Budget()
        budget.reserve(media.TOTAL)
        with self.assertRaises(TimeoutError):
            budget.reserve(1)
        budget.until = 0
        with self.assertRaises(TimeoutError):
            budget.timeout()
