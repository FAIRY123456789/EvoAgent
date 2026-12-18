from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "fixtures/p7.json").read_text("utf-8"))
EXAMPLE = FIXTURE.pop("message")
NAMES = {"clear_fh": "正手高远球", "fw_fh_back": "正手后退步法", "fw_fh_net": "正手上网步法"}
Day = Annotated[str, Field(pattern=r"^\d{4}-\d\d-\d\d$")]
Id = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]


def dump(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(v):
    return hashlib.sha256(dump(v).encode()).hexdigest()


def need(condition, status=409, reason="计划或训练记录已变化，请刷新。"):
    if not condition:
        raise HTTPException(status, reason)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Slot(Strict):
    day: Day
    seconds: int = Field(ge=0, le=86400)
    court: bool | None
    partner: bool | None
    equipment: bool | None = None


class Move(Strict):
    taskId: Id
    days: list[Day] = Field(min_length=1, max_length=14)
    firstGroups: int = Field(default=0, ge=0, le=3)


class Form(Strict):
    intent: Literal["ADJUST", "PREVIEW"] = "ADJUST"
    moves: list[Move] = Field(default_factory=list, max_length=8)
    keep: list[Id] = Field(default_factory=list, max_length=12)
    windows: list[Slot] = Field(default_factory=list, max_length=14)
    skillIds: list[Id] = Field(default_factory=list, max_length=3)
    goal: Literal["综合", "步法", "高远球"] | None = None


class Version(Strict):
    baseVersion: int = Field(ge=0)


class Submit(Version):
    planId: Id | None
    text: str | None = Field(default=None, min_length=1, max_length=500)
    fields: Form | None = None
    parentDraftId: Id | None = None

    @model_validator(mode="after")
    def scope(self):
        if (self.text is None) == (self.fields is None) or self.text is not None and not self.text.strip():
            raise ValueError("text xor fields")
        return self


class Record(Version):
    actualCount: int = Field(gt=0, le=20)
    unit: Literal["次"]


class Demo(Strict):
    profile: Literal["first", "sample"]


def sample():
    s = deepcopy(FIXTURE)
    s["factVersion"] = 1
    s["completed"][0]["at"] = "2026-12-17T18:55:00+08:00"
    return s


def build(form, pid):
    need(form and form.goal and form.skillIds and not form.moves and not form.keep, 422, "请选择训练目标、练习与时段。")
    allowed = {"综合": set(NAMES), "步法": {"fw_fh_back", "fw_fh_net"}, "高远球": {"clear_fh"}}
    need(set(form.skillIds) <= allowed[form.goal] and len(set(form.skillIds)) == len(form.skillIds), 422, "目标与练习不符。")
    seed = sample()
    seed.update(planId=pid, version=0, factVersion=0, completed=[])
    seed["tasks"] = [t for t in seed["tasks"] if t["skillId"] in form.skillIds]
    seed["windows"] = [w.model_dump() for w in form.windows]
    dates = {w.day for w in form.windows}
    need(len(dates) == len(form.windows) and all(t["day"] in dates for t in seed["tasks"]), 422, "请选择包含训练日的时段。")
    return seed


def safe_snapshot(plan):
    # This lab has no authoritative assessment source. Never forward client reports, remarks or identity.
    clean = {k: deepcopy(plan[k]) for k in ("fixture", "clock", "zone", "planId", "version", "catalogVersion",
                                            "factVersion", "windows", "tasks", "completed")}
    clean["evidence"] = []
    return clean


def form_payload(form, plan, creating):
    data = form.model_dump(exclude={"skillIds", "goal"})
    if not creating:
        need(not form.goal and not form.skillIds and form.moves, 422, "请选择改动对象。")
        ids = {t["id"] for t in plan["tasks"]}
        need(all(m.taskId in ids for m in form.moves) and set(form.keep) <= ids, 422, "任务不在计划内。")
        if form.windows:
            need(len(form.windows) == len(plan["windows"]) and {w.day for w in form.windows} ==
                 {w["day"] for w in plan["windows"]}, 422, "只能修改已有时段。")
    return data


def owner_task(s, block):
    for task in s["tasks"]:
        if block in task["blocks"]:
            return task
    raise HTTPException(404, "未找到该组。")


def apply_verified(plan, result):
    """Second boundary check on persisted draft. No client diff enters this function."""
    p, req = result["proposal"], result["change"]
    need(p["outcome"] == "READY" and p["confirmable"] and p["intent"] == req["intent"] == "ADJUST")
    need(p["baseVersion"] == plan["version"] and not p["evidenceRefs"])
    after = deepcopy(plan)
    after["windows"] = req["windows"]
    done = {e["blockId"] for e in plan["completed"] if e.get("verified") and e.get("taskId") and e.get("blockId")}
    windows = {w["day"]: w for w in after["windows"]}
    need(set(windows) == {w["day"] for w in plan["windows"]} and len(windows) == len(after["windows"]))
    used = dict.fromkeys(windows, 0)
    moves = {m["taskId"]: m for m in req["moves"]}
    changes = {d["blockId"]: d for d in p["diff"]}
    need(len(changes) == len(p["diff"]) and (changes or plan["version"] == 0))
    for t in after["tasks"]:
        move = moves.get(t["id"])
        left = [b for b in t["blocks"] if b not in done]
        movable = left[:move["firstGroups"] or None] if move else []
        target = None
        for b in left:
            old = t.get("dates", {}).get(b, t["day"])
            day = old
            if b in changes:
                d = changes.pop(b)
                need(b in movable and not t["locked"] and t["id"] not in req["keep"])
                need(d["taskId"] == t["id"] and d["from"] == old and d["to"] != old)
                day = d["to"]
                t.setdefault("dates", {})[b] = day
            if b in movable:
                need(day in move["days"] and target in (None, day))
                target = day
            need(day in windows and all(windows[day].get(k) is True for k in t["requires"]))
            used[day] += t["secPerBlock"]
            need(used[day] <= windows[day]["seconds"])
    need(not changes and p["daily"] == [{"day": d, "used": used[d], "limit": windows[d]["seconds"]} for d in sorted(used)])
    after["version"] += 1
    return after


def display(plan, result):
    p = deepcopy(result["proposal"])
    today = plan["clock"][:10]
    diff = {d["blockId"]: d["to"] for d in p["diff"]}
    sections = {"已完成": [], "今天": [], "以后": [], "保持不变": []}
    done = {e.get("blockId"): e for e in plan["completed"] if e.get("verified") and e.get("taskId")}
    for t in plan["tasks"]:
        groups = {}
        for b in t["blocks"]:
            if b in done:
                event = done[b]
                sections["已完成"].append(f'{NAMES[t["skillId"]]} {event["actualCount"]}{event["unit"]}')
                continue
            day = diff.get(b, t.get("dates", {}).get(b, t["day"]))
            part = ("今天" if day == today else "以后") if b in diff or plan["version"] == 0 else "保持不变"
            groups[part, day] = groups.get((part, day), 0) + 1
        for (part, day), n in groups.items():
            sections[part].append(f'{day[5:]} {NAMES[t["skillId"]]} {n}组 · {n*t["secPerBlock"]}秒' + (" · 锁定" if t["locked"] else ""))
    p["sections"] = [{"label": k, "lines": v or ["无"]} for k, v in sections.items()]
    p["basis"] = f'已确认计划 v{plan["version"]} · 已核实记录及可用时段' if plan["version"] else "你选择的练习与时段 · 含休息"
    return p
