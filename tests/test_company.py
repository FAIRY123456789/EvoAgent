import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from fastapi.testclient import TestClient
from gateway import meter
from gateway.app import create_app, LabStore, BASE


def test_weekly_shared_cap_and_concurrent_reservation(tmp_path, monkeypatch):
    path=tmp_path/"budget.sqlite"
    day=["2026-12-31"]
    monkeypatch.setattr(meter,"local_day",lambda:day[0])
    assert meter.WEEK_LIMIT==10_000_000 and meter.HOLD==125_000
    assert meter.remaining_calls(path)==80
    # Keep only eight holds free. Existing dated charges in this week survive the change.
    with meter.transaction(path) as db:
        db.executemany("INSERT INTO daily_usage(day,status,micros) VALUES(?,?,?)",[
            ("2026-12-27","200",1_000_000), ("2026-12-28","CARRY",1_000_000),
            ("2026-12-29","200",8_000_000)])
    assert meter.remaining_calls(path)==8
    def call(_):
        try:
            return meter.reserve(path)
        except ValueError as error:
            assert str(error)=="BUDGET"
            return None
    with ThreadPoolExecutor(12) as pool:
        ids=[x for x in pool.map(call,range(16)) if x]
    assert len(ids)==len(set(ids))==8 and meter.remaining_calls(path)==0
    day[0]="2027-01-01"
    assert meter.remaining_calls(path)==0 and call(None) is None
    meter.settle(path,ids[2],dict(input=None,output=None,hit=None,status="TIMEOUT"))
    meter.settle(path,ids[3],dict(input=None,output=None,hit=None,status="200"))
    assert meter.remaining_calls(path)==0
    meter.settle(path,ids[0],dict(input=1000,output=40,hit=0,status="200"))
    assert meter.remaining_calls(path)==0
    meter.settle(path,ids[1],dict(input=1500,output=80,hit=0,status="200"))
    day[0]="2027-01-03"
    assert meter.remaining_calls(path)==1
    late=meter.reserve(path)
    assert meter.remaining_calls(path)==0
    day[0]="2027-01-04"  # Monday in Beijing, new weekly allowance
    assert meter.remaining_calls(path)==80
    meter.reserve(path)
    meter.settle(path,late,dict(input=1000,output=40,hit=0,status="200"))
    assert meter.remaining_calls(path)==79
    with meter.transaction(path) as db:
        assert db.execute("SELECT day,micros FROM daily_usage WHERE seq=?",(late,)).fetchone()==("2027-01-03",2320)
        assert db.execute("SELECT micros FROM daily_usage WHERE day='2026-12-27'").fetchone()==(1_000_000,)


def test_monday_begins_at_beijing_midnight(tmp_path,monkeypatch):
    class Clock(datetime):
        instant = datetime(2027,1,3,15,59,59,tzinfo=timezone.utc)

        @classmethod
        def now(cls,tz=None):
            return cls.instant.astimezone(tz)

    monkeypatch.setattr(meter,"datetime",Clock)
    path=tmp_path/"midnight.sqlite"
    assert meter.local_day()=="2027-01-03"
    meter.reserve(path)
    assert meter.remaining_calls(path)==79
    Clock.instant=datetime(2027,1,3,16,0,0,tzinfo=timezone.utc)
    assert meter.local_day()=="2027-01-04" and meter.remaining_calls(path)==80


def test_undated_ledger_migrates_only_once(tmp_path,monkeypatch):
    path=tmp_path/"legacy.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE usage(input_tokens INTEGER,output_tokens INTEGER)")
        db.executemany("INSERT INTO usage VALUES(?,?)",[(1000,40),(None,None)])
    monkeypatch.setattr(meter,"local_day",lambda:"2026-12-18")
    assert meter.remaining_calls(path)==78
    monkeypatch.setattr(meter,"local_day",lambda:"2026-12-20")
    assert meter.remaining_calls(path)==78
    monkeypatch.setattr(meter,"local_day",lambda:"2026-12-21")
    assert meter.remaining_calls(path)==80
    with meter.transaction(path) as db:
        assert db.execute("SELECT day,micros FROM daily_usage WHERE status='CARRY'").fetchall()==[
            ("2026-12-18",meter.HOLD+2320)]
        assert db.execute("SELECT count(*) FROM usage").fetchone()==(2,)


def test_company_access_and_expiry(monkeypatch):
    now=[100]
    monkeypatch.setattr("gateway.app.remaining_calls", lambda: 2)
    digest=hashlib.sha256(b"EXAMPLE12345").hexdigest()
    store=LabStore(None,strategy="LIVE_AGENT",now=lambda:now[0])
    with TestClient(create_app(store,digest)) as c:
        assert c.get("/mode").json()["company"]
        for url in ["/","/studio.css","/studio.js","/shuttle.svg"]:
            assert c.get(url).status_code==200
        assert c.post(BASE+"/demo/session",json={"profile":"sample"}).status_code==404
        assert c.post(BASE+"/demo/stop").status_code==404
        assert c.post(BASE+"/demo/live",headers={"X-EvoSmash":"live"}).status_code==403
        headers={"X-EvoSmash":"live","X-EvoSmash-Invite":"EXAM-PLE1-2345"}
        def issue():
            token=c.post(BASE+"/demo/live",headers=headers).json()["token"]
            return {"Authorization":"Bearer "+token}
        def get(h):
            return c.get(BASE+"/plans/current",headers=h)
        a,b=issue(),issue()
        p=get(a).json()["plan"]
        assert p["planId"]!=get(b).json()["plan"]["planId"]
        assert c.post(BASE+"/adjustments",json={"planId":p["planId"],"baseVersion":3,"text":"单练"},
                      headers={**b,"Idempotency-Key":"test-other"}).status_code==404
        now[0]+=10805
        assert get(a).status_code==401
        assert get(issue()).status_code==200 and len(store.tokens)==1
