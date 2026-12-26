# -*- mode: python ; coding: utf-8 -*-
# Folica を、Python の無い Windows で動く形にまとめる。scripts/build_app.py から使う。

import re
import sys
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

ROOT = Path(SPEC).resolve().parents[1]
PACKAGE = ROOT / "src" / "folica"
VERSION = re.search(r'__version__ = "([\d.]+)"', (PACKAGE / "__init__.py").read_text(encoding="utf-8")).group(1)
NUMBERS = tuple([*map(int, VERSION.split(".")), 0, 0, 0, 0][:4])

a = Analysis(
    [str(PACKAGE / "__main__.py")],
    pathex=[str(ROOT / "src")],
    datas=[(str(PACKAGE / "assets"), "folica/assets")],
    # Graphica をソースから動かすために同じ .venv に入れてあるもの。Folica は使わない
    excludes=["matplotlib", "numpy", "scipy", "pandas", "openpyxl", "tkinter", "PIL.ImageTk", "pytest", "setuptools"],
)
# QtNetwork のために、PATH にある OpenSSL(Git のものなど)が拾われる。更新の確認には Windows の通信の部品を使うので、外す
a.binaries = [b for b in a.binaries if not re.fullmatch(r"lib(crypto|ssl)-3-x64\.dll", b[0])]
ours = tuple(str(Path(p).resolve()).lower() for p in (ROOT, sys.prefix, sys.base_prefix))
strangers = [b[1] for b in a.binaries if not str(Path(b[1]).resolve()).lower().startswith(ours)]
if strangers:
    raise SystemExit("この PC のほかのソフトの部品が混ざっています: " + ", ".join(strangers))

exe = EXE(
    PYZ(a.pure), a.scripts, [],
    exclude_binaries=True, name="Folica", console=False, upx=False, icon=str(PACKAGE / "assets" / "folica.ico"),
    version=VSVersionInfo(
        ffi=FixedFileInfo(filevers=NUMBERS, prodvers=NUMBERS),
        kids=[
            StringFileInfo([StringTable("041104B0", [
                StringStruct("FileDescription", "Folica"), StringStruct("ProductName", "Folica"),
                StringStruct("FileVersion", VERSION), StringStruct("ProductVersion", VERSION), StringStruct("OriginalFilename", "Folica.exe"),
            ])]),
            VarFileInfo([VarStruct("Translation", [0x0411, 1200])]),
        ],
    ),
)
COLLECT(exe, a.binaries, a.datas, name="Folica", upx=False)
