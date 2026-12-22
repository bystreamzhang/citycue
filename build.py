"""Build a portable static release from the validated public catalogue only."""
import base64
import hashlib
import json
from pathlib import Path

import catalog
import ops
from ops import visits

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"


def embedded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")


def atlas_data():
    return {path.stem[6:]:catalog.parse(path.read_bytes()) for path in sorted(WEB.glob("atlas-*.json"))}


def render(data):
    def read(name):
        return (WEB / name).read_text(encoding="utf-8")

    style = read("style.css") + "\n" + read("extra.css")
    for name in ("wuhan.svg", "fuzhou.svg"):
        scene = base64.b64encode((WEB / name).read_bytes()).decode("ascii")
        style = style.replace(name, "data:image/svg+xml;base64," + scene)
    # Public titles/notes never become executable script or HTML.
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    scripts = [read(name + ".js") for name in ("art", "engine", "map", "traffic", "app")]
    if any("</script" in code.lower() for code in scripts):
        raise ValueError("Unexpected script delimiter")
    markup = read("index.html").replace("/*STYLE*/", style).replace(
        "<!--SCRIPTS-->", "\n".join("<script>" + code + "</script>" for code in scripts))
    markup = markup.replace("/*ATLAS*/", embedded(atlas_data()))
    history = visits.load()
    markup = markup.replace("/*LATEST_VISIT*/", embedded(history[-1] if history else None))
    version = hashlib.sha256((markup + encoded).encode()).hexdigest()[:16]
    payload = json.dumps({**data, "version": version}, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return markup.replace("/*CATALOG*/", payload.replace("<", "\\u003c")), version


def build(dest=ROOT / "dist", posters=False):
    data = catalog.load()
    dest.mkdir(parents=True, exist_ok=True)
    if posters:
        import media_cache
        print("Posters", media_cache.prepare(data,dest,ROOT/"data"/"media"))
    html, version = render(data)
    (dest / "index.html").write_bytes(html.encode())
    (dest / "version.json").write_text(json.dumps({"version": version}), encoding="utf-8")
    raw=json.dumps(ops.load_runs(), ensure_ascii=False, separators=(",",":")).replace("<","\\u003c")
    report=(WEB/"metrics.html").read_text("utf-8").replace("/*RUNS*/",raw)
    report=report.replace("/*TRAFFIC*/",embedded(visits.load()[-90:]))
    (dest/"metrics.html").write_bytes(report.encode("utf-8"))
    print("CityCue", version, [(c["id"],len(c["events"])) for c in data["cities"]])


if __name__ == "__main__":
    import argparse
    cli=argparse.ArgumentParser()
    cli.add_argument("--posters",action="store_true",help="Cache official posters during deployment")
    build(posters=cli.parse_args().posters)
