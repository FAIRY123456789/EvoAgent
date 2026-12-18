"""Loopback-only FastAPI adapter. Credentials are ephemeral and valid only for synthetic profiles."""
import json
import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .contracts import (Demo, EXAMPLE, NAMES, Record, Submit, Version, apply_verified, build, digest,
                        display, dump, form_payload, need, owner_task, safe_snapshot, sample)
from .deepseek_demo import TASKS, approved, remaining_calls, valid_sentence

BASE = "/api/training/v2"


def internal(port, key):
    def preview(payload, fault=""):
        # Do not inherit a system proxy or pass through the user's bearer.
        response = httpx.post(f"http://127.0.0.1:{port}/internal/v1/plan-preview",
                              headers={"X-Lab-Service": key, "X-Lab-Replay-Fault": fault},
                              json=payload, timeout=15, trust_env=False)
        response.raise_for_status()
        return response.json()
    return preview


def uid():
    return uuid.uuid4().hex


class LabStore:
    def __init__(self, preview, db=":memory:", strategy="R", now=time.time):
        self.preview, self.strategy, self.now = preview, strategy, now
        self.lock = threading.RLock()
        self.db = sqlite3.connect(db, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(Path(__file__).with_name("001_up.sql").read_text("utf-8"))
        self.db.execute("UPDATE drafts SET status='FAILED', error='RETRY' WHERE status='PENDING'")
        self.pool = ThreadPoolExecutor(2, "preview")
        self.capacity = threading.BoundedSemaphore(8)
        self.tokens = {}
        self.users = {"first", "sample"}
        with self.tx():
            if not self.plan("sample"):
                self.seed("sample", sample())

    def close(self):
        self.pool.shutdown(wait=True)
        self.db.close()

    @contextmanager
    def tx(self):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield
                self.db.commit()
            except BaseException:
                self.db.rollback()
                raise

    def row(self, sql, *args):
        return self.db.execute(sql, args).fetchone()

    def plan(self, user):
        row = self.row("SELECT snapshot FROM plans WHERE owner=?", user)
        return json.loads(row[0]) if row else None

    def seed(self, user, s):
        self.db.execute("INSERT INTO plans VALUES (?,?,?,?,?)",
                        (user, s["planId"], s["version"], s["factVersion"], dump(s)))
        for e in s["completed"]:
            if e.get("taskId") and e.get("blockId") and e["verified"]:
                self.session(user, s, e)

    def session(self, user, s, e):
        # The only training-record INSERT. Uses the caller's transaction.
        self.db.execute("""INSERT INTO sessions(event_id,owner,plan_id,task_id,block_id,reps_per_set,unit,event_time)
                           VALUES(?,?,?,?,?,?,?,?)""", (e["eventId"], user, s["planId"], e["taskId"], e["blockId"],
                                                       e["actualCount"], e["unit"], e["at"]))

    def save(self, user, old, after):
        n = self.db.execute("""UPDATE plans SET snapshot=?,version=?,facts=?
                               WHERE owner=? AND plan_id=? AND version=? AND facts=?""",
                            (dump(after), after["version"], after["factVersion"], user, old["planId"],
                             old["version"], old["factVersion"])).rowcount
        need(n == 1)

    def event(self, kind, stable):
        self.db.execute("INSERT OR IGNORE INTO demo_events VALUES(?,?,?)", (kind, stable, self.now()))

    def receipt(self, user, op, key, body, action):
        need(key and 8 <= len(key) <= 100, 422, "需要幂等键。")
        fingerprint = digest(body)
        with self.tx():
            row = self.row("SELECT * FROM receipts WHERE owner=? AND op=? AND request_key=?", user, op, key)
            if row:
                need(row["digest"] == fingerprint, 409, "幂等键已用于其他请求。")
                return json.loads(row["response"])
            response = action(fingerprint)
            self.db.execute("INSERT INTO receipts VALUES(?,?,?,?,?)", (user, op, key, fingerprint, dump(response)))
            return response

    def draft(self, user, did):
        row = self.row("SELECT * FROM drafts WHERE id=? AND owner=?", did, user)
        need(row, 404, "未找到草案。")
        need(self.now() < row["expires"] and row["status"] != "EXPIRED", 410, "草案已过期，请重新试算。")
        return row

    def snapshot(self, user, row):
        current = self.plan(user)
        need((current is None) == (row["base"] == 0))
        plan = json.loads(row["seed"]) if current is None else current
        need(digest(safe_snapshot(plan)) == row["base_hash"])
        return plan

    def submit(self, user, key, body):
        jobs = []

        def enqueue(fingerprint):
            current = self.plan(user)
            if current:
                need(body.planId == current["planId"], 404, "未找到计划。")
                need(current["version"] == body.baseVersion)
            else:
                need(body.baseVersion == 0 and body.planId is None and not body.parentDraftId, 409)
            plan = safe_snapshot(current or build(body.fields, uid()))
            hash_ = digest(plan)
            did, now = uid(), self.now()
            fields = form_payload(body.fields, plan, not current) if body.fields else None
            text = body.text
            if body.parentDraftId:
                parent = self.draft(user, body.parentDraftId)
                need(parent["status"] == "DONE" and not parent["parent"] and hash_ == parent["base_hash"])
                prev = json.loads(parent["result"])
                need(prev["proposal"]["outcome"] == "ASK")
                if not fields:
                    need(prev["proposal"]["reasonCodes"] == ["UNKNOWN_RESOURCE"] and
                         text in ("能", "不能", "可以", "没有", "有"), 422, "请使用手动调整。")
                    change = prev["change"]
                    fields = {k: change[k] for k in ("intent", "moves", "keep", "windows")}
                    question = prev["proposal"]["question"]
                    resource = "partner" if "搭档" in question else "court" if "场地" in question else "equipment"
                    for w in fields["windows"]:
                        if w["day"] == question[:10]:
                            need(w[resource] is None)
                            w[resource] = text in ("能", "可以", "有")
                    text = None
            self.db.execute("""UPDATE drafts SET status='EXPIRED' WHERE owner=? AND status IN ('PENDING','DONE')
                               AND id NOT IN (SELECT draft_id FROM commits)""", (user,))
            self.db.execute("""INSERT INTO drafts(id,owner,base,digest,created,expires,status,parent,base_hash,seed)
                               VALUES(?,?,?,?,?,?,'PENDING',?,?,?)""",
                            (did, user, body.baseVersion, fingerprint, now, now+600, body.parentDraftId, hash_,
                             None if current else dump(plan)))
            strategy = self.strategy
            if strategy == "DEMO_AGENT":
                strategy = "A" if approved(user, plan, text) else "R"
            if strategy == "LIVE_AGENT":
                strategy = "R"
                if text is not None:
                    need(plan["fixture"] == "DEMO_ONLY" and plan["catalogVersion"] == "demo-1", 403, "仅支持模拟计划。")
                    need(valid_sentence(text), 422, "请只输入训练需求，删除密钥、电话等个人信息。")
                    need(remaining_calls()>0, 429, "团队本周额度不足，请在北京时间下周一零点后再试。")
                    strategy = "A"
            need(self.capacity.acquire(False), 503, "本地队列已满，请稍后再试。")
            jobs.append((did, now, {"snapshot": plan, "snapshotHash": hash_, "text": text,
                                    "fields": fields, "strategy": strategy}))
            return {"draftId": did}

        try:
            reply = self.receipt(user, "submit", key, body.model_dump(), enqueue)
            if jobs:
                self.pool.submit(self.process, *jobs[0])
            return reply
        except BaseException:
            if jobs:
                self.capacity.release()
            raise

    def process(self, did, started, payload):
        status, result, error = "FAILED", None, "RETRY"
        try:
            if self.now()-started < 15:
                obj = self.preview(payload)
                p = obj["proposal"]
                need(p["snapshotHash"] == payload["snapshotHash"] and p["baseVersion"] == payload["snapshot"]["version"])
                if p["confirmable"]:
                    apply_verified(payload["snapshot"], obj)
                status, result, error = "DONE", dump(obj), None
        except Exception:
            # Never log text, provider errors or HTTP bodies.
            error = "PREVIEW_FAILED"
        finally:
            try:
                with self.tx():
                    if self.now()-started >= 15:
                        status, result, error = "FAILED", None, "TIMEOUT"
                    self.db.execute("""UPDATE drafts SET status=?,result=?,error=?
                                       WHERE id=? AND status='PENDING' AND expires>?""",
                                    (status, result, error, did, self.now()))
            finally:
                self.capacity.release()

    def poll(self, user, did):
        with self.tx():
            row = self.draft(user, did)
            if row["status"] == "PENDING" and self.now()-row["created"] >= 15:
                self.db.execute("UPDATE drafts SET status='FAILED',error='TIMEOUT' WHERE id=?", (did,))
                row = self.draft(user, did)
            data = dict(status=row["status"], draftId=did, error=row["error"])
            if data["status"] == "DONE":
                plan = self.snapshot(user, row)
                obj = json.loads(row["result"])
                data["proposal"] = display(plan, obj)
                data["trace"] = obj["trace"]
                data["allowAnswer"] = not row["parent"] and obj["proposal"]["reasonCodes"] == ["UNKNOWN_RESOURCE"]
                self.event("draft_shown", did)
            return data

    def confirm(self, user, did, key, body):
        def commit(_):
            prior = self.row("SELECT response FROM commits WHERE draft_id=? AND owner=?", did, user)
            if prior:
                response = json.loads(prior["response"])
                need(body.baseVersion == response["version"]-1)
                return response
            row = self.draft(user, did)
            need(row["status"] == "DONE" and row["base"] == body.baseVersion)
            before = self.snapshot(user, row)
            obj = json.loads(row["result"])
            need(obj["proposal"]["snapshotHash"] == row["base_hash"])
            after = apply_verified(before, obj)
            if not row["base"]:
                self.seed(user, after)
            else:
                self.save(user, before, after)
            response = dict(planId=after["planId"], version=after["version"])
            self.db.execute("INSERT INTO commits VALUES(?,?,?)", (did, user, dump(response)))
            self.event("draft_confirmed", did)
            if self.row("SELECT count(*) FROM commits WHERE owner=?", user)[0] > 1:
                self.event("adjustment_reused", did)
            return response
        return self.receipt(user, "confirm", key, [did, body.model_dump()], commit)

    def complete(self, user, pid, bid, key, body):
        def register(_):
            s = self.plan(user)
            need(s and s["planId"] == pid, 404, "未找到计划。")
            need(s["version"] == body.baseVersion)
            t = owner_task(s, bid)
            need(t["unit"] == body.unit and body.actualCount <= t["count"], 422, "实际量或单位不符。")
            need(not self.row("SELECT 1 FROM sessions WHERE plan_id=? AND block_id=?", pid, bid))
            need(t.get("dates", {}).get(bid, t["day"]) == s["clock"][:10], 409, "只能记录当天的练习。")
            e = dict(eventId=uid(), taskId=t["id"], blockId=bid, actualCount=body.actualCount,
                     unit=body.unit, verified=True, at=s["clock"])
            self.session(user, s, e)
            after = dict(s, factVersion=s["factVersion"]+1, completed=[*s["completed"], e])
            self.save(user, s, after)
            self.event("block_completed" if body.actualCount == t["count"] else "partial_recorded", pid+"/"+bid)
            return {"eventId": e["eventId"], "actualCount": e["actualCount"], "whole": body.actualCount == t["count"]}
        return self.receipt(user, "complete", key, [pid, bid, body.model_dump()], register)


def create_app(store, invite_hash=None):
    company=invite_hash is not None
    if company and (store.strategy!="LIVE_AGENT" or not re.fullmatch("[a-f0-9]{64}",invite_hash)):
        raise ValueError("Company access configuration missing")
    expiry={}
    companions={}
    def reap():
        # Expire simulated user data together with its bearer. All company state is in memory.
        for token in [key for key,until in expiry.items() if until<=store.now()]:
            owner=store.tokens.pop(token)
            companions.pop(owner,None)
            expiry.pop(token)
            store.users.discard(owner)
            store.db.execute("DELETE FROM demo_events WHERE stable_id IN (SELECT id FROM drafts WHERE owner=?)",(owner,))
            for table in ("commits","receipts","sessions","drafts","plans"):
                store.db.execute(f"DELETE FROM {table} WHERE owner=?",(owner,))

    @asynccontextmanager
    async def life(_):
        yield
        store.close()

    app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
    if company:
        accessible=re.compile(BASE+r"/(?:demo/live|companion|plans/current|adjustments(?:/[0-9a-f]{32}(?:/confirm)?)?)")
        @app.middleware("http")
        async def restrict(request, call_next):
            path=request.url.path
            if path not in ("/","/studio.css","/studio.js","/portrait.js","/portrait.css","/shuttle.svg","/mode") and not accessible.fullmatch(path):
                return JSONResponse({"detail":"未开放此功能。"}, status_code=404)
            if request.headers.get("sec-fetch-site")=="cross-site" and request.method!="GET":
                return JSONResponse({"detail":"请从体验页面提交。"}, status_code=403)
            return await call_next(request)
    if store.strategy == "LIVE_AGENT":
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1","localhost","testserver"])

        @app.get("/")
        def home():
            return FileResponse(Path(__file__).with_name("studio.html"), headers={
                "Cache-Control":"no-store", "X-Frame-Options":"DENY",
                "Content-Security-Policy":"default-src 'none'; connect-src 'self'; img-src 'self' data:; "
                                          "style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                "Referrer-Policy":"no-referrer","X-Robots-Tag":"noindex, nofollow"})

        @app.get("/mode")
        def mode():
            return JSONResponse({"company":company},headers={"Cache-Control":"no-store"})

        @app.get("/studio.css")
        @app.get("/studio.js")
        @app.get("/portrait.css")
        @app.get("/portrait.js")
        @app.get("/shuttle.svg")
        def asset(request: Request):
            name=request.url.path.rsplit("/",1)[-1]
            media={"studio.css":"text/css","studio.js":"application/javascript","shuttle.svg":"image/svg+xml",
                   "portrait.css":"text/css","portrait.js":"application/javascript"}
            return FileResponse(Path(__file__).with_name(name),media_type=media[name],headers={"Cache-Control":"no-cache"})

        @app.post(BASE+"/demo/live")
        def new_demo(request: Request):
            need(request.client and request.client.host in ("127.0.0.1","::1","testclient")
                 and request.headers.get("X-EvoSmash")=="live", 403, "请从体验页面进入。")
            if company:
                provided=request.headers.get("X-EvoSmash-Invite","").strip().upper().replace("-","")
                need(hmac.compare_digest(hashlib.sha256(provided.encode()).hexdigest(),invite_hash),403,"体验码不正确，请核对后再试。")
            # A browser tab gets a fresh synthetic user. Starting over never edits an old plan.
            profile, token = uid(), secrets.token_urlsafe()
            s = sample()
            s["planId"] = uid()
            s["completed"][0]["eventId"] = uid()
            with store.tx():
                reap()
                need(len(expiry)<350,503,"体验人数较多，请稍后再试。")
                store.seed(profile,s)
                store.tokens[token]=profile
                expiry[token]=store.now()+3*3600
                store.users.add(profile)
            return JSONResponse({"token":token},headers={"Cache-Control":"no-store"})

    @app.exception_handler(RequestValidationError)
    async def invalid(_, exc):
        return JSONResponse({"detail": "请求字段不符合约定。"}, status_code=422)

    def require_user(authorization: str = Header("")):
        token = authorization.removeprefix("Bearer ")
        user = store.tokens.get(token) if authorization.startswith("Bearer ") else None
        need(user and (token not in expiry or expiry[token]>store.now()), 401, "会话已过期，请开启新对话。")
        need(user in store.users, 403, "此账号未开通演示。")
        return user

    if store.strategy=="LIVE_AGENT":
        from .companion import Companion, Request as CompanionRequest

        def assistant(user=Depends(require_user)):
            with store.lock:
                if user not in companions:
                    companions[user]=Companion()
                return companions[user]

        @app.get(BASE+"/companion")
        def overview(coach=Depends(assistant)):
            with coach.lock:
                return JSONResponse(coach.state(full=True),headers={"Cache-Control":"no-store"})

        @app.post(BASE+"/companion")
        def interact(body: CompanionRequest,coach=Depends(assistant)):
            return JSONResponse(coach.respond(body),headers={"Cache-Control":"no-store"})

    if store.strategy == "LIVE_AGENT" and not company:
        @app.post(BASE+"/demo/stop")
        def stop_service(request: Request, user=Depends(require_user)):
            need(request.headers.get("X-EvoSmash")=="stop" and
                 request.headers.get("origin")==str(request.base_url).rstrip("/"),403,"仅限本机。")
            request.app.state.shutdown()
            return {"stopped": True}

    @app.post(BASE+"/demo/session")
    def login(request: Request, body: Demo):
        need(request.client and request.client.host in ("127.0.0.1", "testclient", "::1"), 403)
        token = secrets.token_urlsafe()
        store.tokens[token] = body.profile
        return {"token": token, "profile": body.profile}

    @app.get(BASE+"/plans/current")
    def current(reference: str | None = None, user=Depends(require_user)):
        with store.lock:
            s = store.plan(user)
            return {"plan": safe_snapshot(s) if s else None, "example": EXAMPLE, "names": NAMES,
                    "live": store.strategy=="LIVE_AGENT",
                    "remainingCalls": remaining_calls() if store.strategy=="LIVE_AGENT" else None,
                    "agentTasks": TASKS if store.strategy == "DEMO_AGENT" and s and
                                  approved(user, safe_snapshot(s), TASKS[0]["text"]) else [],
                    "reference": "NO_VERIFIED_SOURCE" if reference else None, "fixture": "DEMO_ONLY"}

    @app.get(BASE+"/plans/{pid}/blocks/{bid}")
    def practice(pid: str, bid: str, user=Depends(require_user)):
        with store.lock:
            s = store.plan(user)
            need(s and s["planId"] == pid, 404, "未找到计划。")
            t = owner_task(s, bid)
            return {"task": t, "name": NAMES[t["skillId"]], "version": s["version"],
                    "record": next((e for e in s["completed"] if e.get("blockId") == bid and e.get("taskId")==t["id"]), None)}

    @app.post(BASE+"/adjustments", status_code=202)
    def submit(body: Submit, user=Depends(require_user), idempotency_key: str = Header("")):
        if company:
            need(body.text is not None and body.fields is None,422,"请输入一句训练需求。")
        return store.submit(user, idempotency_key, body)

    @app.get(BASE+"/adjustments/{did}")
    def poll(did: str, user=Depends(require_user)):
        return store.poll(user, did)

    @app.delete(BASE+"/adjustments/{did}")
    def cancel(did: str, user=Depends(require_user)):
        with store.tx():
            store.draft(user, did)
            need(not store.row("SELECT 1 FROM commits WHERE draft_id=?", did))
            store.db.execute("UPDATE drafts SET status='EXPIRED' WHERE id=?", (did,))
            return {"status": "EXPIRED"}

    @app.post(BASE+"/adjustments/{did}/confirm")
    def confirm(did: str, body: Version, user=Depends(require_user), idempotency_key: str = Header("")):
        return store.confirm(user, did, idempotency_key, body)

    @app.post(BASE+"/plans/{pid}/blocks/{bid}/complete")
    def complete(pid: str, bid: str, body: Record, user=Depends(require_user), idempotency_key: str = Header("")):
        return store.complete(user, pid, bid, idempotency_key, body)
    return app
