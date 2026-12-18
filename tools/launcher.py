"""Local Windows starter. Do not persist credentials or change machine-wide environment."""
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import webbrowser
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
JAR = ROOT/"target/training-lab-1.0.0.jar"
STUDIO_PORT = 18185
STUDIO_URL = f"http://127.0.0.1:{STUDIO_PORT}/"
LIVE_URL = "http://127.0.0.1:18170/"
COMPANY = ROOT/".local/company-url.txt"
CLI = Path(os.getenv("EVOSMASH_WX_CLI", r"C:\Program Files (x86)\Tencent\微信web开发者工具\cli.bat"))


def live_ready(url=LIVE_URL):
    try:
        import httpx
    except ImportError:
        raise SystemExit("请先运行 python -m pip install -r requirements.txt。") from None
    try:
        page = httpx.get(url, timeout=1, trust_env=False)
    except httpx.HTTPError:
        return False
    # The Java-backed demo may still be running an older training page.
    titles = ["<title>羽球宝 · 我的羽球搭子</title>"]
    if url == LIVE_URL:
        titles.append("<title>羽球宝 · 实时调整训练</title>")
    if page.status_code != 200 or not any(title in page.text for title in titles):
        raise SystemExit(f"端口 {urlsplit(url).port} 已被其他服务占用，请检查正在运行的本地服务。")
    return True


def open_when_ready():
    for _ in range(180):
        if live_ready(STUDIO_URL):
            webbrowser.open(STUDIO_URL)
            return
        time.sleep(0.5)
    print("服务启动后请打开", STUDIO_URL)


def team_url():
    """Only open a user-configured HTTPS page. Never forward an invitation code."""
    try:
        url = COMPANY.read_text("utf-8-sig").strip()
        parsed = urlsplit(url)
        if (url.lower().startswith("https://") and parsed.hostname
                and parsed.hostname.lower().rstrip(".") not in {"example.org", "example.net", "example.com"}
                and not parsed.hostname.lower().rstrip(".").endswith(".invalid")
                and parsed.username is None and parsed.password is None
                and not parsed.query and not parsed.fragment
                and (parsed.port is None or parsed.port > 0)
                and not any(c.isspace() or c == "\\" or ord(c) < 32 for c in url)):
            return url
    except (OSError, ValueError):
        pass
    raise SystemExit("请检查 .local/company-url.txt，仅填写自有团队的 HTTPS 网页地址，不附带体验码。"
                     "无团队地址可直接运行 python lab.py studio --port 18185。")


def run():
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    if "--check" in sys.argv:
        try:
            import lab
            java = bool(lab.java21())
        except ImportError:
            raise SystemExit("请先运行 python -m pip install -r requirements.txt。") from None
        except (OSError, RuntimeError, subprocess.SubprocessError):
            java = False
        print("JDK 21", java, "微信 CLI", CLI.is_file(), "演示包", JAR.is_file())
        return
    team = COMPANY.is_file()
    print("羽球宝  /  个性化训练\n")
    print("  1  打开历史结果回放（离线）")
    print("  5  微信开发者工具和本地规则服务")
    if team:
        print("  7  打开团队网页，进入后手动输入体验码")
    else:
        print("  7  打开本地训练网页（离线，无需密钥或 Java）")
        print("  2  需要搭档的任务优先      使用 DeepSeek")
        print("  3  周六放不下就改周一      使用 DeepSeek")
        print("  4  周六是否还有时间        使用 DeepSeek")
        print("  6  微信本地排课实验        使用 DeepSeek")
    print("\n使用 DeepSeek 时会发送提问和模拟数据，并按用量计费。请勿填写个人信息。")
    selection = input("请选择菜单编号，直接回车打开离线回放  ").strip() or "1"
    if selection == "1":
        os.startfile(str(ROOT/"agent-demo.html"))
        return
    if team and selection == "7":
        webbrowser.open(team_url())
        return
    if selection not in (("5",) if team else ("2", "3", "4", "5", "6", "7")):
        raise SystemExit("请使用菜单中列出的编号。")
    cmd = [sys.executable, "-X", "utf8", "lab.py"]
    if selection == "7":
        if live_ready(STUDIO_URL):
            webbrowser.open(STUDIO_URL)
            return
        print("未配置团队链接，将启动本地离线训练网页。按 Ctrl+C 停止服务。", STUDIO_URL)
        threading.Thread(target=open_when_ready, daemon=True).start()
        raise SystemExit(subprocess.call(cmd+["studio", "--port", str(STUDIO_PORT)]))
    if selection != "5" and not os.getenv("EVOSMASH_DS_FILE", "").strip():
        raise SystemExit("付费实验需要将 EVOSMASH_DS_FILE 指向自己的密钥文件。"
                         "离线体验请选 7，回放请选 1。")
    if selection in ("5", "6"):
        if CLI.is_file():
            subprocess.run([str(CLI), "open", "--project", str(ROOT/"miniprogram")], check=False)
        if selection == "6" and live_ready():
            print("本地服务已运行，请核对该服务是否开启 DeepSeek。")
            return
        print("也可在微信开发者工具导入 miniprogram 目录。按 Ctrl+C 停止本地服务。")
        args = ["serve"] + (["--deepseek"] if selection=="6" else [])
    else:
        task = {"2":"balance", "3":"backup", "4":"preview"}[selection]
        args = ["tasks", "--task", task, "--deepseek"]
    if JAR.is_file():
        args.append("--built")
    raise SystemExit(subprocess.call(cmd+args))


if __name__ == "__main__":
    run()
