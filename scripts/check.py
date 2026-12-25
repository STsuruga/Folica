"""ruff と pytest を順番に実行する点検スクリプト。"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    commands = [
        [sys.executable, "-m", "ruff", "check", "src", "tests", "scripts"],
        [sys.executable, "-m", "pytest"],
    ]
    for cmd in commands:
        result = subprocess.run(cmd, cwd=ROOT)
        if result.returncode != 0:
            return result.returncode
    print("check.py: OK (ruff + pytest passed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
