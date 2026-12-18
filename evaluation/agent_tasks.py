"""Three independent sandbox exercises, never a blind benchmark."""
import json
from time import perf_counter

from gateway.contracts import ROOT
from gateway.deepseek_demo import TASKS, MODEL
from .run import session, actual_diff


def run(preview, stats, live, selected):
    rows = []
    for task in TASKS:
        if selected and task["id"] != selected:
            continue
        start = len(stats)
        with session(preview, "DEMO_AGENT" if live else "A") as (player, _):
            print("\n"+task["title"]+"  /  "+("DeepSeek" if live else "离线替身"), flush=True)
            print(task["text"], flush=True)
            t = perf_counter()
            did = player.submit(task["text"])
            draft = player.poll(did)
            result, trace = draft["proposal"], draft["trace"]
            ms = round((perf_counter()-t)*1000)
            assert player.plan()["version"] == 3
            for section in result["sections"]:
                print(section["label"], " · ".join(section["lines"]))
            calls = stats[start:]
            details = dict(task=task["id"], provider=MODEL if live else "replay", status=result["outcome"],
                           intent=result["intent"], diff=actual_diff(result), elapsedMs=ms, trace=trace,
                           providerCalls=calls, version=3, confirmed=False)
            rows.append(details)
            print("工具", " → ".join(trace["tools"]) or "直接解析", "用时", ms, "ms",
                  "回退", trace["fallbackReason"] or "无", "计划 v3 未写入")
            if calls:
                print("HTTP", [r["status"] for r in calls], "输入/输出 tokens",
                      sum(r["input"] or 0 for r in calls), sum(r["output"] or 0 for r in calls))
            if live and (not calls or any(c["status"] != "200" for c in calls)):
                print("真实调用未成功，停止后续外部请求。")
                break
    path = ROOT/".local"/("agent-live.json" if live else "agent-replay.json")
    path.parent.mkdir(exist_ok=True)
    existing = json.loads(path.read_text("utf-8")) if selected and path.exists() else []
    saved = [r for r in existing if r["task"] not in {item["task"] for item in rows}]
    path.write_text(json.dumps(saved+rows, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")
    if live and any(not r["providerCalls"] or r["trace"]["fallbackReason"] for r in rows):
        raise SystemExit(2)
