"""Single-process local driver. Java child receives an ephemeral loopback credential."""
import argparse
import os
import secrets
import signal
import shutil
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from gateway.app import LabStore, create_app, internal
from gateway.contracts import ROOT


def java21():
    home = Path(os.environ.get("JAVA_HOME", "/nonexistent"))
    if os.name != "nt" and (home/"bin/java").is_file():
        v = subprocess.check_output([str(home/"bin/java"), "-version"], stderr=subprocess.STDOUT, text=True)
        if 'version "21.' in v:
            return str(home)
    candidates = [home]
    if os.name == "nt":
        candidates.extend((Path.home()/".vscode/extensions").glob("redhat.java*/jre/21.*"))
        candidates.extend(Path("D:/Program Files/JetBrains").glob("*/jbr"))
    if shutil.which("javac"):
        candidates.append(Path(shutil.which("javac")).resolve().parents[1])
    for path in candidates:
        exe = path/"bin"/("javac.exe" if os.name == "nt" else "javac")
        if exe.is_file() and "javac 21." in subprocess.check_output([str(exe), "-version"], text=True):
            return str(path)
    raise RuntimeError("Set JAVA_HOME to JDK 21")


def build(online=False):
    env = dict(os.environ, JAVA_HOME=java21())
    env["PATH"] = str(Path(env["JAVA_HOME"])/"bin")+os.pathsep+env["PATH"]
    wrapper = [str(ROOT/"mvnw.cmd")] if os.name == "nt" else ["sh", "mvnw"]
    subprocess.run([*wrapper, "-B", "-ntp", *([] if online else ["-o"]), "package"],
                   check=True, env=env, cwd=ROOT)


@contextmanager
def engine(mode="off", bridge_config=None):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    key = secrets.token_urlsafe(40)
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "TEMP", "TMP", "HOME", "USERPROFILE",
                                         "LOCALAPPDATA", "LANG") if k in os.environ}
    env.update(LAB_SERVICE_KEY=key, LAB_INTERNAL_PORT=str(port), LAB_MODEL_MODE=mode)
    if mode == "deepseek-demo":
        env.update(bridge_config)
    if mode == "local":
        for k in ("LAB_MODEL_URL", "LAB_MODEL_NAME", "LAB_MODEL_KEY", "LAB_MODEL_TIMEOUT_MS", "LAB_APPROVED_MAX_CALLS"):
            if k in os.environ:
                env[k] = os.environ[k]
    path = Path(java21())/"bin"/("java.exe" if os.name == "nt" else "java")
    flags = ["-Xms48m", "-Xmx192m", "-XX:+UseSerialGC", "-XX:ActiveProcessorCount=2",
             "-XX:ReservedCodeCacheSize=48m", "-Dserver.tomcat.threads.max=10"] if os.getenv("EVOSMASH_COMPANY") else []
    proc = subprocess.Popen([str(path), *flags, "-Dfile.encoding=UTF-8", "-jar", str(ROOT/"target/training-lab-1.0.0.jar")],
                            env=env, cwd=ROOT)
    try:
        start = time.monotonic()
        while time.monotonic()-start < 70:
            if proc.poll() is not None:
                raise RuntimeError("Java did not start")
            try:
                with socket.create_connection(("127.0.0.1", port), 0.3):
                    break
            except OSError:
                time.sleep(.15)
        else:
            raise TimeoutError("Java startup")
        yield port, internal(port, key)
    finally:
        proc.terminate()
        try:
            proc.wait(6)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def wechat(preview):
    import threading
    import uvicorn
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        app = create_app(LabStore(preview))
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            env = dict(os.environ, LAB_WX_PORT=str(port))
            subprocess.run(["node", "--test", "tests/wechat.test.js"], env=env, check=True)
        finally:
            server.should_exit = True
            thread.join(18)


@contextmanager
def training_engine(live, limit=4, offline="replay", free_input=False):
    if live:
        from gateway.deepseek_demo import bridge
        with bridge(limit, free_input) as (config, stats), engine("deepseek-demo", config) as (_, preview):
            yield preview, stats
    else:
        with engine(offline) as (_, preview):
            yield preview, []


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("demo", "verify", "serve", "prepare", "blind", "tasks","studio"))
    parser.add_argument("--deepseek", action="store_true", help="Use DeepSeek for live simulated plans or the CLI exercises")
    parser.add_argument("--task", choices=("balance", "backup", "preview"))
    parser.add_argument("--built", action="store_true")
    parser.add_argument("--cases", type=Path)
    parser.add_argument("--port", type=int, default=18170)
    parser.add_argument("--persist-demo", action="store_true")
    parser.add_argument("--company", action="store_true", help="Require company invitation, remove local administration")
    parser.add_argument("--local-model", action="store_true", help="Only explicitly approved, free loopback model")
    args = parser.parse_args()
    os.chdir(ROOT)
    if args.company:
        if args.command!="serve" or not args.deepseek or args.persist_demo:
            parser.error("--company requires serve --deepseek and isolated sessions")
        os.environ["EVOSMASH_COMPANY"]="1"
    if args.deepseek and args.command not in ("tasks", "serve"):
        parser.error("--deepseek is only available for isolated tasks and the local demo")
    if args.command == "prepare":
        build(True)
        return
    if args.command == "blind" and not args.cases:
        parser.error("--cases is required")
    if args.local_model and (args.command != "blind" or os.getenv("LAB_APPROVED_ZERO_COST") != "yes"
                             or int(os.getenv("LAB_APPROVED_MAX_CALLS", "0")) <= 0):
        parser.error("Local model requires blind mode, explicit zero-cost approval and a positive call cap")
    if args.command=="studio":
        # Standalone synthetic demo. Never connect to the production model or ledger.
        import uvicorn
        os.environ.pop("EVOSMASH_COMPANY",None)
        os.environ.pop("EVOSMASH_DS_FILE",None)
        app=create_app(LabStore(None,strategy="LIVE_AGENT"))
        uvicorn.run(app,host="127.0.0.1",port=args.port,access_log=False,proxy_headers=False)
        return
    if not args.built:
        build()
    if args.command == "tasks":
        from evaluation.agent_tasks import run
        with training_engine(args.deepseek, 4 if args.task else 12) as (preview, stats):
            run(preview, stats, args.deepseek, args.task)
        return
    if args.command == "serve":
        import uvicorn
        from gateway.deepseek_demo import MAX_CALLS
        with training_engine(args.deepseek, MAX_CALLS, "off", free_input=args.deepseek) as (preview, _):
            db = ":memory:"
            if args.persist_demo:
                (ROOT/".local").mkdir(exist_ok=True)
                db = ROOT/".local/demo.sqlite"
            invite = Path(os.environ["EVOSMASH_INVITE_DIGEST"]).read_text("ascii").strip() if args.company else None
            app = create_app(LabStore(preview, db, strategy="LIVE_AGENT" if args.deepseek else "R"), invite)
            server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port, access_log=False,
                                                   proxy_headers=False))
            app.state.shutdown = lambda: setattr(server,"should_exit",True)
            # Uvicorn re-raises the original signal after its own graceful shutdown.
            # Keep the engine context alive until its Java child has been reaped.
            def exit_service(*_):
                raise SystemExit(0)
            previous = signal.signal(signal.SIGTERM,exit_service)
            try:
                server.run()
            finally:
                signal.signal(signal.SIGTERM,previous)
        return
    with engine("local" if args.local_model else "replay" if args.command in ("verify", "blind") else "off") as (port, preview):
        if args.command == "demo":
            from evaluation.run import demo
            demo(preview)
        elif args.command == "blind":
            from evaluation.blind import evaluate
            evaluate(args.cases, preview, args.local_model)
        else:
            import pytest
            from evaluation.run import evaluate
            from tests import runtime
            runtime.preview, runtime.port = preview, port
            rc = pytest.main(["-q", "tests", "-p", "no:cacheprovider", "--tb=short"])
            if rc:
                raise SystemExit(rc)
            evaluate(preview)
            wechat(preview)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
