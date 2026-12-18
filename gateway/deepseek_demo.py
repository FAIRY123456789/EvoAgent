"""Metered DeepSeek bridge. Free input requires an explicit local live session."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import os
from pathlib import Path
import re
import secrets
from threading import Thread

import httpx

from .contracts import ROOT, sample, safe_snapshot
from .token_optimizer import check_optimizer, optimize
from .meter import LEDGER, reserve, settle, remaining_calls

TASKS = json.loads((ROOT/"fixtures/agent-tasks.json").read_text("utf-8"))
MODEL = "deepseek-flash"
ENDPOINT = "https://api.deepseek.com/chat/completions"
# Java's per-process circuit breaker is separate from the persistent weekly meter.
MAX_CALLS = 2_000_000_000


def valid_sentence(value):
    return (isinstance(value, str) and 0 < len(value.strip()) <= 500
            and not re.search(r"(?i)sk-[a-z0-9_-]{16,}|bearer\s+[\w.-]{12,}|\b1[3-9]\d{9}\b",value))


def approved(user, plan, text):
    return (user == "sample" and plan == safe_snapshot(sample())
            and any(t["text"] == text for t in TASKS))


def validate_request(req, free_input=False):
    messages = req["messages"]
    if not 2 <= len(messages) <= 12 or [m["role"] for m in messages[:2]] != ["system", "user"]:
        raise ValueError("SHAPE")
    if any(m["role"] not in ("assistant","tool") for m in messages[2:]):
        raise ValueError("ROLE")
    data = json.loads(messages[1]["content"])
    if not valid_sentence(data["text"]) or (not free_input and data["text"] not in {t["text"] for t in TASKS}):
        raise ValueError("TASK")
    snapshot = data["snapshot"]
    if snapshot["evidence"] or snapshot["zone"] != "Asia/Shanghai" or not all(
            t["skillId"] in ("clear_fh", "fw_fh_back", "fw_fh_net") and t["variantId"].startswith("demo-")
            for t in snapshot["tasks"]):
        raise ValueError("SCOPE")
    payload = {"model": MODEL, "messages": messages, "temperature": 0, "max_tokens": 512,
               "thinking":{"type":"disabled"}, "stream":False}
    if req.get("tools"):
        if any(t["function"]["name"] not in ("readPlan","readProgress","previewChange","readEvidence","findDrills") for t in req["tools"]):
            raise ValueError("TOOL")
        payload["tools"] = req["tools"]
    return optimize(payload)


def read_model_key():
    """Read only an explicitly configured credential file, never a guessed user path."""
    configured = os.getenv("EVOSMASH_DS_FILE", "").strip()
    if not configured:
        raise RuntimeError(
            "请将 EVOSMASH_DS_FILE 指向自己的密钥文件。"
            "免费体验请运行 python lab.py studio --port 18185。"
        )
    try:
        key = Path(configured).read_text("utf-8-sig").strip()
    except (OSError, ValueError):
        raise RuntimeError("无法读取 EVOSMASH_DS_FILE 指定的 UTF-8 文件，请检查路径和权限。") from None
    if not re.fullmatch(r"sk-[a-zA-Z0-9_-]{28,120}", key):
        raise ValueError("密钥文件格式不正确，请检查 EVOSMASH_DS_FILE 指向的文件。")
    return key


@contextmanager
def bridge(max_calls=4, free_input=False):
    if (ROOT/".local"/"company-url.txt").is_file():
        raise RuntimeError("此工作目录已配置团队网页，本机付费调用已停用。")
    check_optimizer()
    key = read_model_key()
    ticket = secrets.token_urlsafe(32)
    usage_file = LEDGER
    usage_file.parent.mkdir(exist_ok=True)
    stats = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if (self.path != "/v1/chat/completions" or
                    not hmac.compare_digest(self.headers.get("Authorization", ""), "Bearer "+ticket)):
                self.send_error(403)
                return
            try:
                size = int(self.headers.get("Content-Length","0"))
                if not 0 < size <= 96000:
                    raise ValueError("SIZE")
                raw = validate_request(json.loads(self.rfile.read(size)), free_input)
                seq = reserve(usage_file)
            except Exception:
                self.send_error(400)
                return
            record = {"status":"NETWORK", "input":None, "output":None, "hit":None}
            response = None
            try:
                response = httpx.post(ENDPOINT, content=raw, headers={
                    "Content-Type":"application/json","Authorization":"Bearer "+key},
                    timeout=httpx.Timeout(10,connect=4), trust_env=False, follow_redirects=False)
                record["status"] = str(response.status_code)
                if response.status_code == 200:
                    body = response.json()
                    usage = body["usage"]
                    record.update(input=int(usage["prompt_tokens"]),output=int(usage["completion_tokens"]),
                                  hit=int(usage.get("prompt_cache_hit_tokens",0)))
                    # No chain-of-thought or provider identifiers in application history.
                    for choice in body["choices"]:
                        choice["message"].pop("reasoning_content",None)
                    data = json.dumps(body,ensure_ascii=False).encode("utf-8")
            except httpx.TimeoutException:
                record["status"] = "TIMEOUT"
            except httpx.TransportError:
                record["status"] = "NETWORK"
            except Exception:
                record["status"] = "PROTOCOL"
            finally:
                settle(usage_file,seq,record)
                if not free_input:
                    stats.append(record)
            if record["status"] != "200":
                self.send_error(502)
                return
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    class Server(ThreadingHTTPServer):
        daemon_threads = False

        def handle_error(self, request, client_address):
            pass

    with Server(("127.0.0.1",0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield dict(LAB_MODEL_NAME=MODEL, LAB_MODEL_URL=f"http://127.0.0.1:{server.server_port}/v1",
                       LAB_MODEL_KEY=ticket, LAB_MODEL_TIMEOUT_MS="11000",
                       LAB_LIVE_INPUT="yes" if free_input else "no",
                       LAB_APPROVED_MAX_CALLS=str(min(max_calls,MAX_CALLS))), stats
        finally:
            server.shutdown()
            thread.join(2)
