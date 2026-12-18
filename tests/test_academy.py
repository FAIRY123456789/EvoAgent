"""Synthetic-only tests for retrieval, personalization and sources."""
from copy import deepcopy

import pytest

from gateway.academy import AXES, RANKS, customize, knowledge, people, recommend

AREAS = [{"id":"science", "name":"科兴科学园", "lat":22.55, "lon":113.94},
         {"id":"bay", "name":"深圳湾体育中心", "lat":22.52, "lon":113.95}]
ROSTER = people(AREAS)
ME = ROSTER[0]


def test_synthetic_roster():
    assert ROSTER == people(AREAS)
    assert len({p["id"] for p in ROSTER}) == len({p["name"] for p in ROSTER}) == 48
    assert {p["rank"] for p in ROSTER} == set(RANKS)
    assert {p["focus"] for p in ROSTER} == set(AXES)
    assert ME["focus"] == "步伐" and ME["axes"][2]["score"] == 46
    for p in ROSTER:
        assert tuple(a["name"] for a in p["axes"]) == AXES
        assert p["rank"] == RANKS[p["level"]]
        assert all(a["score"] == round(.4*a["self"]+.6*a["video"]) for a in p["axes"])


def test_profile_edit_changes_retrieval_without_mutating_other_sessions():
    old = deepcopy(ME)
    changed = customize(ME, [70]*8, [70,0,70,70,70,70,70,70], "提高短发球稳定性")
    assert ME == old and changed["axes"][1]["score"] == 28
    assert changed["focus"] == recommend("明天练什么", changed)["focus"] == "发球"
    assert recommend("明天练什么", ME)["focus"] == "步伐"
    for bad in ([True]*8, [101]*8, [12]*7, None):
        with pytest.raises(ValueError):
            customize(ME, bad, [70]*8, "接杀")
    with pytest.raises(ValueError):
        customize(ME, [70]*8, [70]*8, " ")


def test_topic_selection_and_constraints():
    for text, focus in [("我想练发球", "发球"), ("想改善接发球", "战术"), ("想练网前步法", "步伐"),
                        ("不练步伐，练高远球", "后场"), ("练习杀球没力的情况", "击球发力")]:
        assert recommend(text, ME)["focus"] == focus
    assert recommend("今天单练", ME)["steps"] != recommend("找个搭子", ME)["steps"]
    assert recommend("心情低落", ME)["tip"] != recommend("", ME)["tip"]
    assert recommend("", ME, feedback="吃力")["steps"] != recommend("", ME, feedback="轻松")["steps"]
    assert all("搭子" not in s["detail"] for p in ROSTER for s in recommend("单练",p)["steps"])
    assert all("双打轮转" != s["title"] for s in recommend("单打战术", ME)["steps"])
    assert not any(s["source"].startswith("EV-4") for s in recommend("不打网前，想练战术", ME)["steps"])


def test_exact_duration_and_source_linkage():
    corpus = {d["id"]:d for d in knowledge()}
    assert len(corpus) == 26
    for minutes in range(10,121):
        p = ROSTER[minutes % len(ROSTER)]
        result = recommend("今晚按我的画像安排", p, minutes)
        assert sum(s["minutes"] for s in result["steps"]) == minutes
        for step, src in zip(result["steps"], result["sources"], strict=True):
            assert step["minutes"] > 0
            assert corpus[step["source"]] == src and src["title"] == step["title"]
    for minutes in (False, 9, 121):
        with pytest.raises(ValueError):
            recommend("单练", ME, minutes)
