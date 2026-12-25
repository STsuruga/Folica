"""ruff と pytest を順番に実行する点検スクリプト。"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    commands = [
        [sys.executable, "-m", "ruff", "check", "src", "tests", "scripts"],
        [sys.executable, "-m", "pytest"],
    ]
    # 別の作業フォルダ(git worktree)から同じ .venv を使っても、このフォルダのコードを調べる。
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1"}
    for cmd in commands:
        result = subprocess.run(cmd, cwd=ROOT, env=env)
        if result.returncode != 0:
            return result.returncode
    print("check.py: OK (ruff + pytest passed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
