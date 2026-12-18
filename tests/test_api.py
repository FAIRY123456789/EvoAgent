import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from evaluation.run import DAYS, BASE_DIFF, Session, session, timed, actual_diff
from gateway.app import BASE, LabStore, create_app, uid
from gateway.contracts import EXAMPLE, NAMES, ROOT, digest, dump, sample
from tests import runtime


@pytest.fixture(scope="module", autouse=True)
def engine():
    if runtime.preview is not None:
        yield
    else:
        from lab import engine
        with engine("replay") as (runtime.port, runtime.preview):
            yield
        runtime.preview = None


def test_service_identity_and_client_contract():
    s = sample()
    response = httpx.post(f"http://127.0.0.1:{runtime.port}/internal/v1/plan-preview",
                          json=dict(snapshot=s, strategy="R", text=EXAMPLE, snapshotHash=digest(s)), trust_env=False)
    assert response.status_code == 401
    with session(runtime.preview) as (a, store):
        assert a.client.get(BASE+"/plans/current").status_code == 401
        for k in ("score", "diff", "strategy", "owner", "assessment"):
            a.req("POST", "/adjustments", dict(planId="p7", baseVersion=3, text=EXAMPLE, **{k: []}), code=422)
        other = Session(a.client, "first")
        other.req("GET", "/plans/p7/blocks/A1", code=404)
        other.complete(code=404)
        assert other.plan() is None
        assert a.req("GET", "/plans/current?reference=A12345")["reference"] == "NO_VERIFIED_SOURCE"
        store.users.remove("sample")
        a.req("GET", "/plans/current", code=403)


def test_free_input_rejects_without_consuming_queue_and_isolates_tabs(monkeypatch):
    monkeypatch.setattr("gateway.app.remaining_calls", lambda: 3)
    with session(runtime.preview, "LIVE_AGENT") as (a, _):
        c = a.client
        assert "羽球宝" in c.get("/").text
        assert c.post(BASE+"/demo/live").status_code == 403
        seen = set()
        for _ in range(2):
            token = c.post(BASE+"/demo/live", headers={"X-EvoSmash":"live"}).json()["token"]
            a.headers = {"Authorization":"Bearer "+token}
            plan = a.plan()
            assert plan["version"] == 3
            seen.add(plan["planId"])
        assert len(seen) == 2
        body = dict(planId=plan["planId"], baseVersion=3, text="Bearer "+"x"*20)
        for _ in range(9):
            a.req("POST", "/adjustments", body, code=422)
        body["text"] = "今天只剩10分钟，明天能自己练的先挪过来，没打完的高远球下周一补。"
        did = a.req("POST", "/adjustments", body, code=202)["draftId"]
        assert a.poll(did)["trace"]["strategy"] == "A"
        assert a.plan()["version"] == 3
        monkeypatch.setattr("gateway.app.remaining_calls", lambda: 0)
        a.req("POST", "/adjustments", body, code=429)


def test_create_confirm_practice_adjust():
    with session(runtime.preview) as (a, store):
        a = Session(a.client, "first")
        windows = sample()["windows"]
        windows[0]["partner"] = True
        form = {"goal": "综合", "skillIds": list(NAMES), "windows": windows}
        body = {"baseVersion": 0, "planId": None, "fields": form}
        key = uid()
        did = a.req("POST", "/adjustments", body, code=202, key=key)["draftId"]
        assert a.req("POST", "/adjustments", body, code=202, key=key)["draftId"] == did
        assert a.poll(did)["proposal"]["confirmable"] and a.plan() is None
        pid = a.confirm(did, 0)["planId"]
        assert a.plan()["version"] == 1
        path = f"/plans/{pid}/blocks/A1"
        assert a.req("GET", path)["task"]["skillId"] == "clear_fh"
        key = uid()
        data = {"baseVersion": 1, "actualCount": 20, "unit": "次"}
        first = a.req("POST", path+"/complete", data, key=key)
        assert first == a.req("POST", path+"/complete", data, key=key)
        assert a.req("GET", path)["record"]["actualCount"] == 20
        did = a.submit(EXAMPLE, planId=pid, baseVersion=1)
        assert actual_diff(a.poll(did)["proposal"]) == BASE_DIFF
        assert a.plan()["version"] == 1
        assert a.confirm(did, 1)["version"] == 2
        assert a.plan()["completed"][0]["eventId"] == first["eventId"]
        assert store.row("SELECT count(*) FROM sessions WHERE owner='first'")[0] == 1


def test_15_reps_no_inferred_credit_and_double_click():
    with session(runtime.preview) as (a, store):
        key = uid()
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: a.complete(n=15, key=key), range(4)))
        assert all(r == results[0] for r in results) and not results[0]["whole"]
        a.complete(n=15, code=409)
        a.complete(n=20, key=key, code=409)
        assert store.row("SELECT reps_per_set FROM sessions WHERE block_id='A2'")[0] == 15
        assert a.poll(a.submit())["proposal"]["reasonCodes"] == ["PARTIAL"]
        assert store.row("SELECT count(*) FROM demo_events WHERE kind='block_completed'")[0] == 0


def test_ordinals_do_not_alias_unbound_history():
    plan = sample()
    plan["completed"].append(dict(plan["completed"][0], taskId=None, eventId="old", blockId=None))
    with session(runtime.preview, plan=plan) as (a, _):
        p = a.poll(a.submit())["proposal"]
        assert actual_diff(p) == BASE_DIFF


@pytest.mark.parametrize("change", ["clock", "catalogVersion", "windows", "factVersion"])
def test_recheck_before_commit(change):
    with session(runtime.preview) as (a, store):
        did, _, _ = timed(a, EXAMPLE)
        s = a.plan()
        if change == "windows":
            s[change][2]["seconds"] -= 60
        else:
            s[change] = {"clock": "2026-12-18T00:00:01+08:00", "catalogVersion": "demo-2", "factVersion": 2}[change]
        with store.tx():
            store.db.execute("UPDATE plans SET snapshot=?", (dump(s),))
        a.confirm(did, code=409)
        assert a.plan()["version"] == 3


def test_expiry_and_cancel_do_not_write():
    now = [1]
    with session(runtime.preview, now=lambda: now[0]) as (a, store):
        did, _, _ = timed(a, EXAMPLE)
        now[0] += 601
        a.confirm(did, code=410)
        a.req("GET", "/adjustments/"+did, code=410)
        newer, _, _ = timed(a, EXAMPLE)
        a.req("DELETE", "/adjustments/"+newer)
        a.confirm(newer, code=410)
        assert a.plan()["version"] == 3


def test_late_and_timeout():
    gate = threading.Event()
    started = threading.Event()
    now = [50]

    def delayed(data):
        if data["text"] == EXAMPLE:
            started.set()
            gate.wait(3)
        return runtime.preview(data)

    with session(delayed, now=lambda: now[0]) as (a, store):
        first = a.submit()
        assert started.wait(1)
        assert a.req("GET", "/adjustments/"+first)["status"] == "PENDING"
        newer = a.submit("高远球放周六")
        assert a.poll(newer)["proposal"]["outcome"] == "READY"
        gate.set()
        store.pool.shutdown(wait=True)
        a.req("GET", "/adjustments/"+first, code=410)
        assert a.plan()["version"] == 3
    gate.clear()
    with session(delayed, now=lambda: now[0]) as (a, store):
        did = a.submit()
        now[0] += 16
        assert a.req("GET", "/adjustments/"+did)["error"] == "TIMEOUT"
        gate.set()
        store.pool.shutdown(wait=True)
        a.confirm(did, code=409)


def test_restart_and_down_migration(tmp_path):
    db = tmp_path/"only-test.sqlite"
    store = LabStore(runtime.preview, db)
    store.db.execute("""INSERT INTO drafts(id,owner,base,digest,created,expires,status,base_hash)
                        VALUES('lost','sample',3,'d',0,9999999999,'PENDING','b')""")
    store.close()
    store = LabStore(runtime.preview, db)
    assert store.poll("sample", "lost")["status"] == "FAILED"
    assert store.plan("sample")["version"] == 3
    store.db.executescript((ROOT/"gateway/001_down.sql").read_text("utf-8"))
    assert store.row("PRAGMA user_version")[0] == 0
    assert store.row("SELECT count(*) FROM sqlite_master WHERE type='table'")[0] == 0
    store.close()


@pytest.mark.parametrize("strategy", list("RSA"))
def test_three_outcomes_and_structured_upper_bound(strategy):
    text = "把剩下的留给周六，放不下就挪到下周一"
    for dest in [2, 3, None]:
        s = sample()
        if dest == 3:
            s["windows"][2]["seconds"] -= 60
        if dest is None:
            for j in "23":
                s["completed"].append(dict(s["completed"][0], blockId="A"+j, eventId="e"+j))
        with session(runtime.preview, strategy, s) as (a, _):
            did, result, _ = timed(a, text)
            assert actual_diff(result["proposal"]) == ({"A2": DAYS[dest], "A3": DAYS[dest]} if dest else {})
            assert result["trace"]["fallbackReason"] is None
            if strategy == "A" and dest == 3:
                assert result["trace"]["tools"] == ["readPlan", "readProgress", "previewChange", "previewChange"]
            fields = {"moves": [{"taskId": "A", "days": [DAYS[2], DAYS[3]]}], "keep": ["C"]}
            oracle = a.poll(a.submit(None, fields=fields))
            assert oracle["trace"]["modelCalls"] == 0
            assert actual_diff(oracle["proposal"]) == actual_diff(result["proposal"])


@pytest.mark.parametrize("fault", ["invalid", "timeout", "repeat", "illegal", "write", "badId"])
def test_replay_fails_closed(fault):
    with session(lambda data: runtime.preview(data, fault), "A") as (a, store):
        did, draft, _ = timed(a, EXAMPLE)
        assert draft["trace"]["fallbackReason"] and draft["trace"]["modelCalls"] <= 2
        assert actual_diff(draft["proposal"]) == BASE_DIFF
        row = store.row("SELECT * FROM drafts WHERE id=?", did)
        assert EXAMPLE not in str(tuple(row))
        assert a.plan()["version"] == 3


def test_held_out_loader_and_oracle_without_label_leak(tmp_path):
    from evaluation.blind import load, run_task, summarize
    exp = {"first":"READY", "outcome":"READY", "intent":"ADJUST", "questionCode":None, "shortage":0,
           "evidenceRefs":[], "write":True, "preserve":["C1","C2","C3","A1"],
           "accepted":[{"targets":["A"],"changes":{"A2":DAYS[2],"A3":DAYS[2]},
                        "daily":[dict(day=d, used=u, limit=l) for d,u,l in
                                 zip(DAYS,[0,540,1080,0],[720,720,1080,600])]}]}
    case = {"id":"regression","sceneGroup":"synthetic","userGroup":"unidentified","category":"simple",
            "snapshot":sample(),"text":"把高远球放周六","expected":exp,
            "goldFields":{"moves":[{"taskId":"A","days":[DAYS[2]]}]}}
    path = tmp_path/"synthetic.json"
    data = dict(developmentUsers=[],developmentScenes=[],cases=[case])
    path.write_text(dump(data), encoding="utf-8")
    assert len(load(path))==1

    def no_labels(payload):
        assert not ({"expected","goldFields","category","case","preserve"} & set(payload))
        return runtime.preview(payload)

    rows = [run_task(case, st, no_labels, False) for st in ("R","S","A","oracle")]
    assert all(r["success"] and not r["calls"] for r in rows)
    assert summarize(rows, False)["simple"]["R"]["first"] == 1
    exp["accepted"][0]["targets"] = ["B"]
    assert not run_task(case,"R",no_labels,False)["success"]
    data["developmentScenes"] = ["synthetic"]
    path.write_text(dump(data), encoding="utf-8")
    with pytest.raises(ValueError):
        load(path)
