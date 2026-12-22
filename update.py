"""Validate or refresh CityCue content. This entry point is for maintainers only."""
import argparse
import json
import sys

import catalog
from catalog.update import refresh


def main(argv=None):
    parser = argparse.ArgumentParser(description="校验城市目录，自动采集或导入维护者已核对的活动")
    parser.add_argument("--city", default="wuhan", help="城市目录编号，默认 wuhan")
    parser.add_argument("--check", action="store_true", help="只校验所有城市，无网络请求")
    parser.add_argument("--dry-run", action="store_true", help="预览变更，不写文件")
    parser.add_argument("--import-file", help="导入 JSON 补丁，不发起网络请求")
    args = parser.parse_args(argv)
    if args.check and (args.import_file is not None or args.dry_run):
        parser.error("--check 不能与导入或采集参数一起使用")
    try:
        if args.check:
            counts = {city["id"]: len(city["events"]) for city in catalog.load()["cities"]}
            print(json.dumps({"valid": counts}, ensure_ascii=False))
            return 0
        summary = refresh(args.city, patch=args.import_file, dry_run=args.dry_run)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if not summary["accepted"]:
            print("没有可核实的活动或撤销记录，保留原文件。", file=sys.stderr)
            return 2
    except (OSError, ValueError, UnicodeError) as exc:
        print(f"更新失败 · {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
