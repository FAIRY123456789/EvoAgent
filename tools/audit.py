"""Metadata only. Does not start an upstream app or open an existing database."""
from __future__ import annotations

import argparse
import ast
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile

LAB = Path(__file__).resolve().parents[1]
REFS = {
    "badminton-coach-ai": ("8141ee24", ["server.py", "miniprogram/project.config.json", "miniprogram/app.json",
                                       "badminton_coach/webapp.py", "pom.xml", "training-agent/pom.xml"]),
    "badminton-web": ("6c933b41", ["survey.html", "report.html"]),
    "badminton-ml": ("d3ecf6ef", ["deploy/serve.py"]),
    "badminton-video-pipeline": ("6a1edb25", ["labels/schema.json"]),
    "badminton-model-hub": ("c3a35763", ["registry/manage.py"]),
}
FILES = {
    "miniprogram/pages/training/training.js": ["onShow", "_genWeekPlan", "adjustments"],
    "miniprogram/pages/training/training.wxml": ["调整这次训练", "weekPlan"],
    "miniprogram/pages/assess/assess.js": ["lastResult", "assessment_id", "full-analysis"],
    "miniprogram/pages/result/result.js": ["dimensions", "radar", "switchTab"],
    "miniprogram/utils/storage.js": ["lastResult", "assessment_id"],
    "miniprogram/pages/practice/practice.js": ["reps:", "reps_per_set", "recommended_sets", "_initMockData", "daily-goals"],
    "badminton_coach/training_planner.py": ["primary_score", "score", "sorted", "[:3]"],
    "badminton_coach/amateur_training.py": ["/api/training/plan", "_parse_volume", "SKILL_BANK.update"],
    "badminton_coach/training_tracker.py": ["get_daily_goals", "reps_per_set", "/record"],
    "badminton_coach/full_analysis_api.py": ["standardization", "radar", "_mock", "_pipeline"],
    "badminton_coach/skill_grader.py": ["footwork", "40"],
    "badminton_coach/auth_api.py": ["require_user", "/api/user/history", "/api/me/assessment"],
    "badminton_coach/webapp.py": ["_enrich", "assessment", "dimensions", "primary_score", "score"],
}


def read(path):
    return path.read_text(encoding="utf-8-sig", errors="replace") if path.is_file() else ""


def git(path, *args):
    p = subprocess.run(["git", "-C", str(path), "--no-optional-locks", *args], capture_output=True, text=True,
                       errors="replace", timeout=20)
    return p.stdout.strip() if p.returncode == 0 else ""


def detect(roots):
    found = {}
    for root in roots:
        if not root.is_dir():
            continue
        for folder, dirs, files in os.walk(root):
            p = Path(folder)
            if p == LAB or p.is_symlink():
                dirs.clear()
                continue
            dirs[:] = [d for d in dirs if d not in (".git", "node_modules", ".venv","target","__pycache__")
                       and not (p/d).is_symlink()]
            if p.name in REFS:
                found[p.name] = p
            elif (p/"badminton_coach").is_dir() and (p/"miniprogram").is_dir():
                found["badminton-coach-ai"] = p
    return found


def bank(root):
    combined = {}
    for filename, key in (("amateur_training", "SKILL_BANK"), ("skill_definitions_full", "EXTENDED_SKILL_BANK")):
        src = read(root/"badminton_coach"/(filename+".py"))
        for node in ast.parse(src).body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                if any(isinstance(t, ast.Name) and t.id == key for t in targets):
                    try:
                        combined.update(ast.literal_eval(node.value))
                    except (ValueError, TypeError):
                        return {"status": "nonliteral, inspect manually"}
        if key == "SKILL_BANK" and not re.search(r"SKILL_BANK\s*\.\s*update\(\s*EXTENDED_SKILL_BANK", src):
            return {"status": "load order unverified"}
    volumes = []

    def visit(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k == "volume" and isinstance(v, str):
                    volumes.append(v)
                else:
                    visit(v)
        elif isinstance(obj, list):
            for row in obj:
                visit(row)
    visit(combined)
    return {"skillIds": len(combined), "literalVolumes": len(volumes), "legacyFallback": "not executed"}


def projection(new):
    # Synthetic schemas only. An unmeasured NULL must stay NULL.
    with tempfile.TemporaryDirectory() as d:
        con = sqlite3.connect(Path(d)/"synthetic.db")
        try:
            con.executescript("CREATE TABLE assessments(primary_score REAL); INSERT INTO assessments VALUES(NULL),(0),(40);")
            if new:
                con.executescript("ALTER TABLE assessments ADD COLUMN score REAL; UPDATE assessments SET score=primary_score;")
            try:
                con.execute("SELECT score FROM assessments")
                old = "ok"
            except sqlite3.OperationalError:
                old = "missing score"
            names = {r[1] for r in con.execute("PRAGMA table_info(assessments)")}
            col = "score" if "score" in names else "primary_score"
            vals = [r[0] for r in con.execute("SELECT "+col+" AS score FROM assessments")]
            assert vals == [None, 0, 40]
            return {"fixture": "synthetic", "oldQuery": old, "projection": col, "nullRetained": True}
        finally:
            con.close()


def audit(roots):
    found = detect(roots)
    report = {}
    for name, (ref, paths) in REFS.items():
        root = found.get(name)
        row = report[name] = {"reference":ref, "status":"not_found"}
        if root is None:
            continue
        top = git(root, "rev-parse", "--show-toplevel")
        head = git(root, "rev-parse", "HEAD") if top else ""
        row.update(status="found", gitRoot=bool(top and Path(top).resolve()==root.resolve()),
                   head=head or None, same=bool(head and head.startswith(ref)), branch=git(root, "branch", "--show-current"),
                   changedCount=len(git(root, "status", "--porcelain").splitlines()),
                   agents=(root/"AGENTS.md").is_file(), files={p:(root/p).is_file() for p in paths})
        if name == "badminton-coach-ai":
            row["markers"] = {p:{key:read(root/p).count(key) for key in keys} for p,keys in FILES.items()}
            row["bank"] = bank(root)
            row["weeklyComparison"] = "manual review required before executing upstream JavaScript"
    return {"repos": report, "syntheticSql":[projection(False), projection(True)],
            "reportPair":[{"level":"L2","weak":"footwork"},{"level":"L5","weak":"power"}],
            "upstreamRuntime":"not executed"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("roots", nargs="*", type=Path)
    args = parser.parse_args()
    # Local compatibility checks need no upstream checkout. Only scan explicit roots.
    print(json.dumps(audit(args.roots), indent=2))
