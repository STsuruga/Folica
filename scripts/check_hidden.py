"""ruff と全部のテストを、画面に窓を出さずに、分けて同時に流す。

テストは本物の窓を使う(offscreen では、この PC の書体が使えない)。見えない別のデスクトップの上で
動かすので、使っている人のじゃまをせず、窓どうしで入力の先を取り合うこともない。
使い方: check_hidden.py [結果を置くフォルダ]
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import win32con
import win32event
import win32file
import win32process
import win32security
import win32service

ROOT = Path(__file__).resolve().parent.parent
LIMIT_S = 300
# 時間のかかるものは、先に分けておく。ほかの画面のテストは、残りの数で割る
HEAVY = (
    ("powerpoint_flow", "share_flow", "picture_flow"), ("graph_edit", "sync_flow"),
    ("graph_edit_restore", "receive_flow"), ("export_flow",),
)
REST = 5


def groups() -> list[list[str]]:
    ui = sorted((ROOT / "tests/ui").glob("test_*.py"))
    heavy = [[ROOT / f"tests/ui/test_{name}.py" for name in names] for names in HEAVY]
    taken = {path for paths in heavy for path in paths}
    rest = [path for path in ui if path not in taken]
    others = sorted(path for path in (ROOT / "tests").rglob("test_*.py") if path not in ui)
    render = [path for path in others if path.parent.name == "render"]
    office = [path for path in others if path.parent.name == "powerpoint"]
    plain = [path for path in others if path not in render and path not in office]
    heavy[0] += office
    made = [plain, render, *heavy, *(rest[n::REST] for n in range(REST))]
    return [[str(path) for path in paths] for paths in made if paths]


def run_hidden(command: list[str], out: Path, name: str) -> int:
    """見えないデスクトップで動かし、終わりの番号を返す。"""
    inherit = win32security.SECURITY_ATTRIBUTES()
    inherit.bInheritHandle = True
    desktop = win32service.CreateDesktop(name, 0, win32con.GENERIC_ALL, inherit)
    written = win32file.CreateFile(
        str(out), win32con.GENERIC_WRITE, win32con.FILE_SHARE_READ, inherit, win32con.CREATE_ALWAYS, 0, None)
    nothing = win32file.CreateFile(
        "NUL", win32con.GENERIC_READ, win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE, inherit, win32con.OPEN_EXISTING, 0, None)
    start = win32process.STARTUPINFO()
    start.lpDesktop = name
    start.dwFlags = win32con.STARTF_USESTDHANDLES
    start.hStdInput, start.hStdOutput, start.hStdError = nothing, written, written
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    process, *_ = win32process.CreateProcess(
        None, subprocess.list2cmdline(command), None, None, True, win32con.CREATE_NO_WINDOW, env, str(ROOT), start)
    if win32event.WaitForSingleObject(process, LIMIT_S * 1000) != win32event.WAIT_OBJECT_0:
        win32process.TerminateProcess(process, 124)
        win32event.WaitForSingleObject(process, 5000)
    code = win32process.GetExitCodeProcess(process)
    desktop.CloseDesktop()
    return code


def main() -> int:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="folica_check_"))
    folder.mkdir(parents=True, exist_ok=True)
    parts = groups()

    def one(n: int) -> tuple[int, str]:
        out = folder / f"part{n}.txt"
        code = run_hidden([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *parts[n]], out, f"FolicaTest{os.getpid()}_{n}")
        return code, out.read_text(encoding="utf-8", errors="replace")

    lint = subprocess.run([sys.executable, "-m", "ruff", "check", "--no-cache", "src", "tests", "scripts"], cwd=ROOT).returncode
    with ThreadPoolExecutor(len(parts)) as pool:
        results = list(pool.map(one, range(len(parts))))
    bad = lint != 0
    passed = 0
    for n, (code, text) in enumerate(results):
        summary = re.search(r"(\d+) passed", text)
        passed += int(summary[1]) if summary else 0
        if code != 0 or summary is None:
            bad = True
            failed = re.findall(r"^(?:FAILED|ERROR) .*", text, re.M)
            last = (text.strip().splitlines() or ["(出力なし)"])[-1]
            print(f"part{n}: 番号 {code}", *failed, last, sep="\n  ")
    print(f"{passed} passed", "" if not bad else "— 通っていないものがあります", f"({folder})")
    return int(bad)


if __name__ == "__main__":
    raise SystemExit(main())
