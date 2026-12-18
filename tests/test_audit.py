import json
from tools.audit import audit
from evaluation.blind import load, summarize
from gateway.contracts import ROOT


def test_metadata_only_and_projection(tmp_path):
    root = tmp_path/"badminton-coach-ai"/"badminton_coach"
    root.mkdir(parents=True)
    (root/"amateur_training.py").write_text("SKILL_BANK={'a':{'volume':'first'}}\nSKILL_BANK.update(EXTENDED_SKILL_BANK)\nraise RuntimeError()")
    (root/"skill_definitions_full.py").write_text("EXTENDED_SKILL_BANK={'a':{'volume':'second'},'b':{'volume':'new'}}")
    report = audit([tmp_path])
    assert report["repos"]["badminton-coach-ai"]["bank"]["skillIds"] == 2
    assert [x["oldQuery"] for x in report["syntheticSql"]] == ["missing score","ok"]


def test_empty_blind_has_no_metrics():
    assert load(ROOT/"evaluation/blank.json") == []
    assert summarize([], False) == {}
