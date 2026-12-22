"""Build a portable static release from the validated public catalogue only."""
import base64
import hashlib
import json
from pathlib import Path

import catalog

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"


def render(data):
    def read(name):
        return (WEB / name).read_text(encoding="utf-8")

    scene = base64.b64encode((WEB / "wuhan.svg").read_bytes()).decode("ascii")
    style = read("style.css").replace("wuhan.svg", "data:image/svg+xml;base64," + scene)
    # Public titles/notes never become executable script or HTML.
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    scripts = [read(name + ".js") for name in ("art", "engine", "app")]
    if any("</script" in code.lower() for code in scripts):
        raise ValueError("Unexpected script delimiter")
    markup = read("index.html").replace("/*STYLE*/", style).replace(
        "<!--SCRIPTS-->", "\n".join("<script>" + code + "</script>" for code in scripts))
    version = hashlib.sha256((markup + encoded).encode()).hexdigest()[:16]
    payload = json.dumps({**data, "version": version}, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return markup.replace("/*CATALOG*/", payload.replace("<", "\\u003c")), version


def build(dest=ROOT / "dist"):
    data = catalog.load()
    html, version = render(data)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "index.html").write_bytes(html.encode())
    (dest / "version.json").write_text(json.dumps({"version": version}), encoding="utf-8")
    print("CityCue", version, [(c["id"],len(c["events"])) for c in data["cities"]])


if __name__ == "__main__":
    build()
