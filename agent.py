"""Optional maintainer CLI. Use the local Codex login. Write a single data packet."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import catalog
import desk
import ops


def collect(command, report, model=None, rates=None, timeout=900):
    # The answer cannot execute repository changes. Discard stdout after
    # extracting just per-turn counts. Never embed raw events in public files.
    now=ops.now()
    result={"base":report["base"],"started_at":now}
    with TemporaryDirectory(dir=desk.ROOT/"data") as folder:
        last=Path(folder)/"answer.json"
        usage=Path(folder)/"usage.jsonl"
        args=[command,"--search","exec","--sandbox","read-only","--json","--ephemeral",
              "--output-last-message",str(last)]
        if model:args+=["--model",model]
        args.append("-")
        prompt=(desk.ROOT/"ops"/"EDITOR.txt").read_text("utf8")
        prompt+="\n当前北京时间 "+now+"。本轮仅返回 JSON，不要操作 Git 或写入文件。队列如下\n"+desk.dump(report)
        error=None
        try:
            with usage.open("wb") as f:
                cp=subprocess.run(args,cwd=desk.ROOT,input=prompt.encode(),stdout=f,
                                  stderr=subprocess.DEVNULL,timeout=timeout,check=False)
            if cp.returncode:error="access"
        except subprocess.TimeoutExpired:
            error="timeout"
        except OSError:
            error="access"
        if error is None:
            try:
                value=catalog.parse(last.read_bytes())
                if not isinstance(value,dict) or value.get("base")!=report["base"]:
                    raise ValueError("wrong base")
                if value.get("failure"):
                    error=value["failure"] if value["failure"] in ops.FAILURES else "other"
                else:
                    result["cities"]=value["cities"]
            except (KeyError,OSError,TypeError,ValueError):
                error="validation"
        if error:result["failure"]=error
        if usage.exists() and not error=="timeout":
            try:
                result["usage"]=ops.read_codex_usage(usage,model,rates)
            except ValueError:
                pass
    return result


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--model",help="Optional public model identifier")
    p.add_argument("--rates",type=Path,help="Optional USD per million input/cached/output")
    p.add_argument("--plan",action="store_true",help="Print a short queue without running Codex")
    args=p.parse_args()
    packet=desk.queue()
    if args.plan:
        print(desk.dump(packet))
        return
    exe=shutil.which("codex")
    if not exe:p.error("Codex CLI not found. Use --plan for a local preview.")
    rates=catalog.parse(args.rates.read_bytes()) if args.rates else None
    ops.usage_info({"model":args.model,"rate_per_million":rates})
    (desk.ROOT/"data").mkdir(exist_ok=True)
    ident=datetime.now(catalog.CHINA).strftime("local-%Y%m%d-%H%M%S")
    output=ops.path_for(desk.ROOT/"inbox",ident)
    result=collect(exe,packet,args.model,rates)
    # Validate all changes before a reviewer publishes this single packet.
    if not result.get("failure"):
        try:
            now=datetime.now(catalog.CHINA)
            if set(result["cities"])!={x["id"] for x in catalog.load()["cities"]}:
                raise ValueError("invalid cities")
            for slug,change in result["cities"].items():
                data=catalog.validate(catalog.parse((catalog.ROOT/slug/"city.json").read_bytes()),slug)
                desk.edit(data,change,now)
        except (KeyError,TypeError,ValueError,AttributeError):
            result.pop("cities",None)
            result["failure"]="validation"
    ops.write_once(output,result)
    print(json.dumps({"packet":output.name,"failure":result.get("failure"),"usage":result.get("usage")}))
    print("Review the packet and commit only that file. CI applies and records it.")
    if result.get("failure"):raise SystemExit(2)


if __name__=="__main__":
    main()
