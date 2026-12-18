"""Local Windows starter. Do not persist credentials or change machine-wide environment."""
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
JAR = ROOT/"target/training-lab-1.0.0.jar"
LIVE_URL = "http://127.0.0.1:18170/"
COMPANY = ROOT/".local/company-url.txt"
CLI = Path(os.getenv("EVOSMASH_WX_CLI", r"C:\Program Files (x86)\Tencent\微信web开发者工具\cli.bat"))


def live_ready():
    import httpx
    try:
        page = httpx.get(LIVE_URL, timeout=1, trust_env=False)
    except httpx.HTTPError:
        return False
    if page.status_code != 200 or "<title>羽球宝 · 实时调整训练</title>" not in page.text:
        raise SystemExit("端口 18170 已被其他服务占用。若已启动规则版，请先在其窗口按 Ctrl+C。")
    return True


def show_live():
    print("实时输入", LIVE_URL)
    webbrowser.open(LIVE_URL)


def open_when_ready():
    for _ in range(180):
        if live_ready():
            show_live()
            return
        time.sleep(0.5)
    print("服务启动后请打开", LIVE_URL)


def run():
    os.chdir(ROOT)
    if "--check" in sys.argv:
        sys.path.insert(0, str(ROOT))
        import lab
        print("JDK 21", bool(lab.java21()), "微信 CLI", CLI.is_file(), "演示包", JAR.is_file())
        return
    print("羽球宝  /  临时改练\n")
    if COMPANY.exists():
        print("  7  打开团队实时训练 · 网页版（默认）")
        print("  1  本机离线回放")
        print("  5  微信本地规则版")
        selection=input("按 Enter 打开实时网页，或输入 1、5 查看本地演示  ").strip() or "7"
        if selection=="7":
            url=COMPANY.read_text("ascii").strip()
            if url!="https://example.org/evosmash/":
                raise SystemExit("请检查公司体验地址。")
            invite=ROOT/".local/invite.local"
            webbrowser.open(url+("#"+invite.read_text("ascii").strip() if invite.is_file() else ""))
            print("团队体验码见 .local 目录下的羽球宝团队体验.txt")
        elif selection=="1":
            os.startfile(str(ROOT/"agent-demo.html"))
        elif selection=="5":
            if CLI.is_file():
                subprocess.run([str(CLI),"open","--project",str(ROOT/"miniprogram")],check=False)
            raise SystemExit(subprocess.call([sys.executable,"-X","utf8","lab.py","serve"]+(["--built"] if JAR.is_file() else [])))
        return
    print("  1  打开本次真实结果回放    免费，离线")
    print("  2  需要搭档的任务优先      使用 DeepSeek")
    print("  3  周六放不下就改周一      使用 DeepSeek")
    print("  4  周六是否还有时间        使用 DeepSeek")
    print("  5  微信开发者工具和本地服务    仅规则")
    print("  6  微信开发者工具和本地服务    DeepSeek 自由输入")
    print("  7  浏览器实时输入              DeepSeek 自由输入（推荐）")
    print("\n实时模式提交后会把输入和模拟计划发送给 DeepSeek，按用量计费。请勿填写个人信息。")
    selection = input("请选择 1–7，直接回车打开离线回放  ").strip() or "1"
    if selection == "1":
        os.startfile(str(ROOT/"agent-demo.html"))
        return
    if selection not in ("2","3","4","5","6","7"):
        return
    cmd = [sys.executable, "-X", "utf8", "lab.py"]
    if selection == "7":
        if live_ready():
            show_live()
            return
        print("正在启动，请保留此窗口。在网页点“停止本地服务”或在此按 Ctrl+C 退出。")
        threading.Thread(target=open_when_ready, daemon=True).start()
        args = ["serve", "--deepseek"]
    elif selection in ("5","6"):
        if CLI.is_file():
            subprocess.run([str(CLI), "open", "--project", str(ROOT/"miniprogram")], check=False)
        if selection == "6" and live_ready():
            print("正在使用已运行的实时服务。")
            return
        print("若开发工具提示登录，请自行操作。可导入本目录下的 miniprogram。按 Ctrl+C 停止本地服务。")
        args = ["serve"] + (["--deepseek"] if selection=="6" else [])
    else:
        task = {"2":"balance", "3":"backup", "4":"preview"}[selection]
        args = ["tasks", "--task", task, "--deepseek"]
    if JAR.is_file():
        args.append("--built")
    raise SystemExit(subprocess.call(cmd+args))


if __name__ == "__main__":
    run()
