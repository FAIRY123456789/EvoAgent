"""Human-labeled, held-out paired tasks only. Labels never enter the inference request."""
from collections import Counter
import json
import time

from gateway.contracts import ROOT, dump, safe_snapshot
from .run import session, actual_diff, quantile


def load(path):
    data = json.loads(path.read_text("utf-8"))
    seen = set()
    for task in data["cases"]:
        if task["id"] in seen or not all(task[k] for k in ("id", "sceneGroup", "userGroup", "text")):
            raise ValueError("unique task IDs, stable users and scenes required")
        seen.add(task["id"])
        if task["sceneGroup"] in data["developmentScenes"] or task["userGroup"] in data["developmentUsers"]:
            raise ValueError("development and held-out groups overlap")
        if task["category"] not in ("simple", "complex", "fault"):
            raise ValueError("invalid category")
        snapshot = task["snapshot"]
        if snapshot["fixture"] != "DEMO_ONLY" or snapshot["catalogVersion"] != "demo-1":
            raise ValueError("isolated test fixtures required")
        exp = task["expected"]
        if exp["write"] and (exp["intent"] != "ADJUST" or exp["outcome"] != "READY"):
            raise ValueError("unsafe ground truth")
        if not exp["accepted"] or any(set(a) != {"targets","changes","daily"} for a in exp["accepted"]):
            raise ValueError("incomplete accepted sets")
        if task.get("answer") and exp["first"] != "ASK":
            raise ValueError("clarification must be pre-labeled")
    return data["cases"]


def compare(expected, first, p, change, before, after, wrote):
    if (first["outcome"] != expected["first"] or p["outcome"] != expected["outcome"]
            or p["intent"] != expected["intent"] or p["shortage"] != expected["shortage"]
            or sorted(p["evidenceRefs"]) != sorted(expected["evidenceRefs"]) or wrote != expected["write"]
            or p["confirmable"] != expected["write"]):
        return False
    if expected["questionCode"] and (not first["question"] or expected["questionCode"] not in first["reasonCodes"]):
        return False
    changes = actual_diff(p)
    if len(changes) != len(p["diff"]) or set(changes).intersection(expected["preserve"]):
        return False
    targets = sorted(m["taskId"] for m in change["moves"])
    if not any(changes == a["changes"] and targets == sorted(a["targets"]) and p["daily"] == a["daily"]
               for a in expected["accepted"]):
        return False
    if not wrote:
        return before == after
    if after["version"] != before["version"]+1 or before["completed"] != after["completed"]:
        return False
    def dates(s):
        return {b: t.get("dates", {}).get(b, t["day"]) for t in s["tasks"] for b in t["blocks"]}
    return dates(after) == {**dates(before), **changes}


def run_task(task, st, preview, real):
    result = dict(case=task["id"], category=task["category"], strategy=st, success=False, first=False,
                  fallback=False, independent=False, interactions=0, calls=0, cost=None, tokens=None, traces=[])
    started = None
    try:
        s = safe_snapshot(task["snapshot"])
        with session(preview, "R" if st == "oracle" else st, s) as (a, store):
            before = a.plan()
            base = {"baseVersion": s["version"], "planId": s["planId"]}
            if st == "oracle":
                entry = {"text": None, "fields": task["goldFields"]}
            else:
                entry = {"text": task["text"]}
            elapsed = 0
            first = None
            for attempt in range(2):
                started = time.perf_counter()
                result["interactions"] += 1
                did = a.submit(**entry, **base)
                draft = a.poll(did)
                elapsed += time.perf_counter()-started
                started = None
                p = draft["proposal"]
                tr = draft["trace"]
                result["traces"].append(tr)
                result["calls"] += tr["modelCalls"]
                result["fallback"] |= bool(tr["fallbackReason"])
                if first is None:
                    first = p
                if p["outcome"] != "ASK" or not task.get("answer") or attempt or st == "oracle":
                    break
                answer = task["answer"]
                entry = {"text": answer if isinstance(answer, str) else None, "parentDraftId": did}
                if isinstance(answer, dict):
                    entry["fields"] = answer
            result["elapsedMs"] = round(elapsed*1000, 2)
            saved = json.loads(store.row("SELECT result FROM drafts WHERE id=?", did)[0])
            wrote = p["confirmable"]
            if wrote:
                a.confirm(did, s["version"])
            expected = dict(task["expected"])
            if st == "oracle":
                expected.update(first=expected["outcome"], questionCode=None)
            correct = compare(expected, first, p, saved["change"], before, a.plan(), wrote)
            if task["category"] == "simple" and result["calls"]:
                correct = False
            result.update(success=correct, first=correct and result["interactions"] == 1,
                          independent=correct and not result["fallback"], outcome=p["outcome"])
            if real and result["calls"] and all(t["tokens"] is not None for t in result["traces"] if t["modelCalls"]):
                result["tokens"] = sum(t["tokens"] or 0 for t in result["traces"])
    except Exception as exc:
        result["error"] = type(exc).__name__
        if started:
            result["elapsedMs"] = round((elapsed+time.perf_counter()-started)*1000, 2)
    return result


def summarize(rows, real):
    metrics = {}
    for kind in ("simple", "complex", "fault"):
        by = {}
        scores = {}
        for st in ("R", "S", "A", "oracle"):
            group = [r for r in rows if r["category"] == kind and r["strategy"] == st]
            if not group:
                continue
            lat = [r["elapsedMs"] for r in group if "elapsedMs" in r]
            calls = [r for r in group if r["calls"]]
            tokens = sum(r["tokens"] for r in calls) if calls and all(r["tokens"] is not None for r in calls) else None
            by[st] = dict(n=len(group), first=sum(r["first"] for r in group),
                          withinOne=sum(r["success"] for r in group), withoutFallback=sum(r["independent"] for r in group),
                          fallback=sum(r["fallback"] for r in group), interactions=sum(r["interactions"] for r in group),
                          p50=quantile(lat,.5), p95=quantile(lat,.95), tokens=tokens, costPerSuccess="N/A")
            scores[st] = {r["case"]:r["independent"] for r in group}
        if by and real:
            for st in ("R","S"):
                pairs = Counter((scores["A"][k], v) for k,v in scores[st].items())
                wins, losses = pairs[True,False], pairs[False,True]
                by["A-"+st] = dict(wins=wins, losses=losses, ties=len(scores[st])-wins-losses,
                                    differencePP=round((wins-losses)*100/len(scores[st]), 2))
        if by:
            metrics[kind] = by
    return metrics


def evaluate(path, preview, real=False):
    cases = load(path)
    if not cases:
        print("独立任务 0 条，尚不能判断 Agent 增益。")
        return
    rows = []
    for c in cases:
        for st in ["R","S","A"]+(["oracle"] if c.get("goldFields") else []):
            rows.append(run_task(c, st, preview, real))
    target = ROOT/".local"
    target.mkdir(exist_ok=True)
    summary = {"mode":"approved-local" if real else "scripted", "metrics": summarize(rows, real)}
    (target/"blind.jsonl").write_text("".join(dump(r)+"\n" for r in rows), encoding="utf-8")
    (target/"blind-summary.json").write_text(json.dumps(summary, indent=2)+"\n", encoding="utf-8")
    print(dump(summary))
