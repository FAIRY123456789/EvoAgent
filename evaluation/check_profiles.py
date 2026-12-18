"""Offline, read-only checks for the project write-up. Run from the lab."""
from collections import Counter
from pathlib import Path
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from gateway import nearby, academy

profiles = academy.people(nearby.locations())
library = {d["id"]: d for d in academy.knowledge()}
counts = Counter()
focus = Counter()
for p in profiles:
    for minutes in range(10,121):
        for solo in (False, True):
            r = academy.recommend("按我的画像安排",p,minutes,solo=solo)
            steps = r["steps"]
            counts["cases"] += 1
            counts["duration"] += sum(s["minutes"] for s in steps) == minutes
            counts["positive"] += all(s["minutes"] > 0 for s in steps)
            counts["linked"] += len(steps)==len(r["sources"]) and all(
                library.get(s["source"]) == src and s["title"]==src["title"]
                for s,src in zip(steps, r["sources"]))
            counts["drill_count"] += len(steps)==(3 if minutes<20 else 4 if minutes<70 else 5)
    before=academy.recommend("按我的画像安排",p,45,solo=True)
    after=academy.recommend("按我的画像安排，今天想练高远球",p,45,solo=True)
    focus[before["focus"]]+=1
    counts["explicit_rear_court"]+=after["focus"]=="后场"
    counts["explicit_clear"]+=after["steps"][1]["title"]=="高远球深度"
    counts["focus_changed"]+=before["focus"]!=after["focus"]
    counts["first_drill_changed"]+=before["steps"][1]["title"]!=after["steps"][1]["title"]
print(counts,focus)
print(len(profiles),len(set(p['rank'] for p in profiles)),len(library))
p=profiles[0]
r=academy.recommend("今天想单练，结合我的视频测评帮我安排 45 分钟。",p,45,solo=True)
print(p['name'],p['goal'],r)
params=dict(day="2026-12-19", hour=19, lat=nearby.locations()[0]['lat'], lon=nearby.locations()[0]['lon'],kind="coach")
for money, minutes in ((200,60),(100,60),(100,40)):
    found=nearby.search("星羽球馆找步伐教练",p,profiles,**params,budget=money,minutes=minutes)
    print(money,minutes,[(x["title"],x["price"],x["detail"]) for x in found['items']],found['note'])
