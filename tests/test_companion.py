"""Company simulation end to end. All model explanations are intercepted in memory."""
from datetime import date
import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from gateway import companion
from gateway.app import BASE, LabStore, create_app

URL = BASE + "/companion"


@pytest.fixture
def team(monkeypatch):
    calls = []

    def explain(context):
        calls.append(context)
        return {"reply": "按模拟画像和球馆资料推荐。", "pick": ""}, "离线测试"

    monkeypatch.setattr(companion.guide, "explain", explain)
    monkeypatch.setattr(companion, "today", lambda: date(2026, 12, 18))
    monkeypatch.setattr("gateway.app.remaining_calls", lambda: 8)
    digest = hashlib.sha256(b"TESTTEAM1234").hexdigest()
    with TestClient(create_app(LabStore(None, strategy="LIVE_AGENT"), digest)) as c:
        def login():
            session = c.post(BASE + "/demo/live", headers={
                "X-EvoSmash":"live", "X-EvoSmash-Invite":"TESTTEAM1234"})
            return {"Authorization":"Bearer " + session.raise_for_status().json()["token"]}

        yield c, login(), login(), calls


def post(client, headers, action, expected=200, **fields):
    r = client.post(URL, headers=headers, json={"action":action, **fields})
    assert r.status_code == expected, r.text[:180]
    if expected == 200:
        assert "no-store" in r.headers["cache-control"]
    return r.json()


def test_company_identity_isolation_and_replanning(team):
    c, a, b, calls = team
    assert c.get(URL).status_code == 401
    post(c, {}, "select", 401, id="u02")
    post(c, {**a, "sec-fetch-site":"cross-site"}, "select", 403, id="u02")
    initial = c.get(URL, headers=a)
    assert initial.status_code == 200 and "no-store" in initial.headers["cache-control"]
    state = initial.json()
    assert len(state["people"]) == 48 and len(state["profile"]["axes"]) == 8
    assert state["plan"][0]["focus"] == "步伐"
    changed = post(c, a, "edit", selfScores=[70]*8, videoScores=[70, 0] + [70]*6,
                   goal="提高短发球稳定性")
    assert changed["profile"]["focus"] == changed["plan"][0]["focus"] == "发球"
    assert post(c, a, "select", id="u02")["profile"]["id"] == "u02"
    assert post(c, a, "select", id="u01")["profile"] == changed["profile"]
    assert c.get(URL, headers=b).json()["profile"] == state["profile"]
    assert not calls


def test_retrieval_private_location_confirmation_and_feedback(team):
    c, a, b, calls = team
    location = post(c, a, "place", id="device", lat=22.55723, lon=113.94421)["location"]
    assert location["id"] == "device" and "lat" not in location and "lon" not in location
    reply = post(c, a, "ask", text="今天临时有事，改到明晚七点，在附近球馆单练高远球一小时，预算100元。")
    assert reply["day"] == "2026-12-19" and reply["minutes"] == 60
    assert reply["origin"] == "离线测试" and len(calls) == 1
    first = reply["sessions"][0]
    assert first["focus"] == "后场" and first["solo"] and first["hour"] == 19
    assert sum(s["minutes"] for s in first["steps"]) == 60
    assert {s["source"] for s in first["steps"]} == {s["id"] for s in first["sources"]}
    assert calls[0]["训练知识"] and calls[0]["候选"]
    context = json.dumps(calls[0], ensure_ascii=False)
    assert all(part not in context for part in ("22.55723", "113.94421", "22.56", "113.94", '"lat"', '"lon"'))
    offer = reply["items"][0]
    assert offer["kind"] == "venue" and offer["price"] <= 100 and offer["source"]
    assert c.get(URL, headers=a).json()["plan"][0]["day"] == "2026-12-18"
    choice = dict(ticket=reply["ticket"], id=offer["id"])
    post(c, b, "choose", 409, **choice)
    saved = post(c, a, "choose", **choice)
    assert saved["plan"][0]["choice"] == offer
    post(c, a, "choose", 409, **choice)
    checkin = dict(ticket=saved["plan"][0]["key"], id="吃力")
    done = post(c, a, "finish", **checkin)
    assert done["history"][0]["cost"] == offer["price"] and done["feedback"] == "吃力"
    post(c, a, "finish", 409, **checkin)
    post(c, a, "ask", text="按画像排一周的训练")
    assert calls[-1]["上次反馈"] == "吃力" and len(calls[-1]["计划"]) == 3
    assert not c.get(URL, headers=b).json()["history"]


def test_local_browse_pause_and_stale_suggestions(team):
    c, a, _, calls = team
    draft = post(c, a, "browse", kind="venue", text="明晚七点的球馆")
    assert draft["items"] and draft["items"][0]["kind"] == "venue"
    paused = post(c, a, "ask", text="手腕疼，能安排练习吗？")
    assert paused["paused"] and "items" not in paused
    post(c, a, "choose", 409, ticket=draft["ticket"], id=draft["items"][0]["id"])
    assert post(c, a, "ask", text="那明天练呢？")["paused"]
    assert not calls


def test_time_location_language_and_price(team):
    c, a, _, _ = team
    def ask(text):
        return post(c,a,"ask",text=text)
    moved=ask("今天临时有事，帮我把训练改到明天晚上，顺便看看附近哪些场地有空。")
    assert moved["day"]=="2026-12-19" and moved["sessions"][0]["hour"]==19
    assert ask("一周三次的训练计划")["day"]=="2026-12-18"
    assert len({x["day"] for x in ask("每周七次练习")["sessions"]})==7
    partners=ask("周末不想单练，找个水平相近的搭子，离我近一点，最多60分钟，人均90元。")
    assert partners["budget"]==90 and partners["kind"]=="partner" and partners["items"]
    teacher=ask("明晚七点去星羽球馆练60分钟步伐，预算200元，帮我找位教练")
    assert teacher["items"][0]["price"]==142
    limit=ask("如果预算只有100元呢")
    assert not limit["items"] and "142" in limit["note"]
    assert ask("那改成40分钟呢")["items"][0]["price"]==95
