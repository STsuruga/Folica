"""配布用の Folica を dist/ に作る。公開はしない。

1. PyInstaller でまとめる  2. 使っている部品の許諾文を入れる  3. Python の場所を隠して動かし、確かめる  4. インストーラーを作る
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from folica import __version__  # noqa: E402

APP = ROOT / "dist" / "Folica"
LGPL = "LGPL-3.0(LGPL-3.0.txt と GPL-3.0.txt)"
PARTS = {
    "PySide6": LGPL, "PySide6_Essentials": LGPL, "PySide6_Addons": LGPL, "shiboken6": LGPL,
    "python-pptx": "MIT", "XlsxWriter": "BSD-2-Clause", "typing_extensions": "PSF-2.0", "lxml": "BSD-3-Clause", "pillow": "MIT-CMU",
    "pypdf": "BSD-3-Clause", "pywin32": "PSF-2.0", "pyinstaller": "GPL-2.0 と、まとめたものを自由に配れる例外",
}


def bundle() -> None:
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
        "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build"), str(ROOT / "packaging" / "folica.spec"),
    ], cwd=ROOT, check=True)


def add_licenses() -> None:
    folder = APP / "licenses"
    folder.mkdir()
    lines = [
        "Folica は MIT License です(Folica.txt)。", "",
        "Folica が使っている部品と、その許諾。それぞれの文は、このフォルダにあります。", "",
        "Qt と PySide6 は、手を加えずに使っています。_internal\\PySide6 にあり、自分で作ったものに差し替えられます。",
        "Qt と PySide6 の元のコードは https://download.qt.io/ にあります。", "",
        f"- Python {sys.version.split()[0]}: PSF-2.0", "- Tabler Icons: MIT",
    ]
    shutil.copyfile(ROOT / "LICENSE", folder / "Folica.txt")
    for text in (ROOT / "packaging" / "licenses").glob("*.txt"):
        shutil.copyfile(text, folder / text.name)
    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", folder / "Python.txt")
    shutil.copyfile(ROOT / "src" / "folica" / "assets" / "icons" / "LICENSE.txt", folder / "Tabler Icons.txt")
    for name, license_name in PARTS.items():
        found = distribution(name)
        lines.append(f"- {name} {found.version}: {license_name}")
        texts = [f for f in found.files or () if "dist-info" in str(f) and any(w in f.name.lower() for w in ("license", "copying"))]
        for number, file in enumerate(t for t in texts if "Commercial" not in t.name):
            shutil.copyfile(found.locate_file(file), folder / f"{name}{f'-{number + 1}' if number else ''}.txt")
    (folder / "最初に読む.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def bare_environment(**extra: str) -> dict[str, str]:
    """Python も Qt も入っていない PC に近い環境。"""
    windows = os.environ["SystemRoot"]
    kept = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "QT", "VIRTUAL_ENV", "_PYI", "FOLICA"))}
    path_key = next((k for k in kept if k.upper() == "PATH"), "PATH")
    return {**kept, path_key: os.pathsep.join([rf"{windows}\System32", windows]), **extra}


def check(app: Path, *extra: str, env: dict[str, str] | None = None) -> None:
    with tempfile.TemporaryDirectory() as folder:
        command = [str(app / "Folica.exe"), "--self-check", folder, *extra]
        done = subprocess.run(command, env=env or bare_environment(), cwd=folder, timeout=120)
        result = Path(folder) / "result.json"
        print(result.read_text(encoding="utf-8") if result.exists() else "結果がありません")
        if done.returncode != 0:
            raise SystemExit(f"まとめた Folica が動きません({done.returncode})")


def installer() -> None:
    places = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6",
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6", Path(os.environ.get("ProgramFiles", "")) / "Inno Setup 6",
    ]
    compiler = next((p / "ISCC.exe" for p in places if (p / "ISCC.exe").is_file()), None)
    if compiler is None:
        raise SystemExit("Inno Setup 6 が見つかりません。インストーラーは作っていません。")
    subprocess.run([str(compiler), "/Q", f"/DAppVersion={__version__}", str(ROOT / "packaging" / "folica.iss")], check=True)
    made = ROOT / "dist" / f"Folica-{__version__}-setup.exe"
    print(f"{made.name}: {made.stat().st_size / 1e6:.0f} MB")


def main() -> int:
    bundle()
    add_licenses()
    print(f"dist/Folica: {sum(f.stat().st_size for f in APP.rglob('*') if f.is_file()) / 1e6:.0f} MB")
    check(APP)
    installer()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
