"""Package public source files and the five named research deliverables."""
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
TOP = {".env.example",".gitignore",".gitattributes","README.md","demo.ps1","demo.sh","lab.py",
       "mvnw","mvnw.cmd","pom.xml","requirements.txt","EvoSmash.cmd","agent-demo.html"}
TOP.add(".env.production.example")
REPORTS = {"reports/market.pdf","reports/project.docx","reports/upgrade.docx",
           "reports/market.html","reports/products.json"}
TOP.update(REPORTS)
FOLDERS = {".mvn","docs","fixtures","src","tests","evaluation","tools","gateway","miniprogram","deploy"}
EXCLUDE = {"__pycache__",".pytest_cache","node_modules","project.private.config.json","local.js"}
EXT = {".md",".json",".jsonl",".xml",".wxml",".wxss",".js",".sql",".py",".properties",".java",".txt",".html"}
EXT.update({".css",".svg",".sh",".service",".conf",".sha256"})
RISK = re.compile(r"(?i)(?:-----BEGIN [A-Z ]*PRIVATE KEY-----|sk-[a-zA-Z0-9_\-]{24,}|"
                  r"(?:api[-_]?key|password|secret|LAB_MODEL_KEY)\s*[:=]\s*['\x22][^\s'\x22]{15,}|"
                  r"Bearer [A-Za-z0-9_/.+-]{25,}|AKIA[A-Z0-9]{16})")


def manifest():
    for file in sorted(ROOT.rglob("*")):
        p = file.relative_to(ROOT)
        if not file.is_file() or (p.as_posix() not in TOP and p.parts[0] not in FOLDERS):
            continue
        if set(p.parts) & EXCLUDE or p.as_posix()=="gateway/live.html":
            continue
        assert not file.is_symlink() and file.resolve().is_relative_to(ROOT)
        assert p.as_posix() in TOP or file.suffix in EXT, p
        if p.as_posix() in REPORTS and p.suffix in {".pdf",".docx"}:
            if p.suffix==".pdf":
                assert file.read_bytes().startswith(b"%PDF-"), p
            else:
                with ZipFile(file) as doc:
                    assert doc.testzip() is None and "word/document.xml" in doc.namelist(), p
                    assert not any(RISK.search(doc.read(s).decode("utf8")) for s in doc.namelist()
                                   if s.endswith((".xml",".rels"))), p
            yield p
            continue
        data = file.read_text("utf-8")
        if RISK.search(data):
            raise ValueError(f"Review sensitive pattern in {p}")
        if p.suffix==".json":
            json.loads(data)
        if p.suffix==".jsonl":
            for line in data.splitlines():
                json.loads(line)
        if p.suffix==".md":
            for link in re.findall(r"\]\(([^)]+)\)", data):
                if "://" not in link:
                    assert (file.parent/link.split("#")[0]).exists(), (p,link)
        yield p


def main():
    files = list(manifest())
    assert TOP.issubset({p.as_posix() for p in files})
    with tempfile.TemporaryDirectory(prefix="training-check-") as tmp:
        def git(*args):
            return subprocess.check_output(["git","-c","core.autocrlf=false","-c","core.safecrlf=false",
                                            *args], cwd=tmp, text=True, encoding="utf-8")

        git("init","--quiet")
        for p in files:
            q = Path(tmp)/p
            q.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/p,q)
        untracked = git("ls-files","--others","--exclude-standard").splitlines()
        assert set(untracked)=={p.as_posix() for p in files}, "review ignored files"
        git("add","-N","--",".")
        git("diff","--check")
    print(f"git diff --check OK, {len(files)} untracked source and report files checked, sensitive patterns 0")
    target = ROOT/".local"
    target.mkdir(exist_ok=True)
    archive = target/"evosmash-training-lab.zip"
    with ZipFile(archive,"w",compression=ZIP_DEFLATED) as out:
        for p in files:
            out.write(ROOT/p,ROOT.name+"/"+p.as_posix())
    with ZipFile(archive) as check:
        assert check.testzip() is None
    print(archive.name, hashlib.sha256(archive.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
