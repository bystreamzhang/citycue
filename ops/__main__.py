"""Run from the repository root with python -m ops."""
import argparse
import json
from pathlib import Path
import sys

import ops


def main(argv=None):
    parser = argparse.ArgumentParser(description="CityCue 更新指标")
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("begin", "finish", "backfill"):
        command = commands.add_parser(action)
        command.add_argument("--id", required=True, dest="ident")
        if action == "begin":
            command.add_argument("--scope", choices=ops.SCOPES, default="agent")
            command.add_argument("--before", type=Path)
        elif action == "finish":
            command.add_argument("--failed", choices=ops.FAILURES)
            src = command.add_mutually_exclusive_group()
            src.add_argument("--usage", type=Path, help="本次任务的用量 JSON 文件")
            src.add_argument("--codex-jsonl", type=Path, help="本次任务专用的 Codex JSONL 文件")
            command.add_argument("--model", help="与 --codex-jsonl 配合填写真实型号")
            command.add_argument("--rates", type=Path, help="与 --codex-jsonl 配合提供三类参考单价 JSON")
        else:
            src = command.add_mutually_exclusive_group(required=True)
            src.add_argument("--base", help="完整的 Git 基线 SHA")
            src.add_argument("--before", type=Path, help="旧版 content 目录")
    args = vars(parser.parse_args(argv))
    action = args.pop("action")
    try:
        result = getattr(ops, action)(**args)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print("记录失败 ·", exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
