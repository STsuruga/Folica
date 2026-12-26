"""配布用にまとめる設定と、まとめた後の確かめ方。まとめること自体は scripts/build_app.py で行う。"""

from __future__ import annotations

import importlib.util
import json
import re
from importlib.metadata import version
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

import folica
from folica import __main__ as entry
from folica import receive
from folica.model.storage import SUFFIX
from folica.self_check import run
from folica.ui.icons import APP_ICON

ROOT = Path(__file__).resolve().parents[1]


def test_self_check_passes_and_writes_what_it_made(qapp, tmp_path: Path) -> None:
    assert run(qapp, [str(tmp_path / "out")]) == 0
    result = json.loads((tmp_path / "out" / "result.json").read_text(encoding="utf-8"))
    assert all(v["ok"] for v in result.values() if isinstance(v, dict))
    made = {"check.pdf", "check.png", "check.tif", "check.svg", "check_shapes.svg", "check.pptx", "check.fol"}
    assert set(result["書き出し"]["detail"]) == made


def test_self_check_reports_a_missing_part(qapp, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("folica.ui.icons.available_icons", lambda: [])
    assert run(qapp, [str(tmp_path)]) == 1
    result = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert not result["画面の部品"]["ok"] and "絵が足りません" in result["画面の部品"]["detail"]
    assert result["書き出し"]["ok"], "1つだめでも、残りを調べる"


def test_installer_waits_for_the_running_app_and_keeps_the_users_files() -> None:
    text = (ROOT / "packaging" / "folica.iss").read_text(encoding="utf-8-sig")
    assert f"AppMutex={entry.RUNNING_NAME}\n" in text and "CloseApplications=no" in text
    assert "[UninstallDelete]" not in text and "localappdata" not in text.lower(), "自動保存の控えには触らない"


def test_installer_opens_only_fol_files() -> None:
    text = (ROOT / "packaging" / "folica.iss").read_text(encoding="utf-8-sig")
    assert SUFFIX == ".fol"
    assert f'Subkey: "Software\\Classes\\{SUFFIX}"; ValueType: string; ValueName: ""; ValueData: "Folica.Document"' in text
    assert f'Subkey: "Software\\Classes\\{SUFFIX}\\OpenWithProgids"' in text
    assert "Classes\\.folica" not in text


def test_installer_tells_graphica_where_folica_is() -> None:
    text = (ROOT / "packaging" / "folica.iss").read_text(encoding="utf-8-sig")
    lines = [line for line in text.splitlines() if r'"Software\Folica\Install"' in line]
    assert [name for name in ("ExePath", "Version", "AddGraph") if any(f'ValueName: "{name}"' in line for line in lines)] == [
        "ExePath", "Version", "AddGraph"]
    note = (ROOT / "docs" / "receive-protocol.md").read_text(encoding="utf-8")
    assert receive.FLAG in note and r"Software\Folica\Install" in note
    assert (receive.RECEIVED, receive.BAD_FILE, receive.NO_ANSWER) == (0, 2, 3), "Graphica と決めた番号"


def test_icon_has_every_size_and_version_is_one() -> None:
    with Image.open(APP_ICON) as icon:
        assert {16, 24, 32, 48, 256} <= {w for w, _h in icon.info["sizes"]}
    assert version("folica") == folica.__version__


def test_icon_is_made_from_the_drawings_in_the_repository(qapp) -> None:
    spec = importlib.util.spec_from_file_location("make_icon", ROOT / "scripts" / "make_icon.py")
    make_icon = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(make_icon)
    with Image.open(APP_ICON) as icon:
        assert {w for w, _h in icon.info["sizes"]} == set(make_icon.SIZES)
        for size in make_icon.SIZES:
            made = icon.ico.getimage((size, size)).convert("RGBA")
            gap = ImageStat.Stat(ImageChops.difference(made, make_icon.draw(size))).mean
            assert max(gap) < 1, f"{size} ピクセルの絵が古い。scripts/make_icon.py を動かす"


def test_fol_files_show_the_app_icon_like_graphica() -> None:
    text = (ROOT / "packaging" / "folica.iss").read_text(encoding="utf-8-sig")
    line = next(line for line in text.splitlines() if r"Folica.Document\DefaultIcon" in line)
    assert 'ValueData: """{app}\\Folica.exe"",0"' in line


def _build_app():
    spec = importlib.util.spec_from_file_location("build_app", ROOT / "scripts" / "build_app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_bundle_carries_every_license_text(tmp_path: Path, monkeypatch) -> None:
    build = _build_app()
    monkeypatch.setattr(build, "APP", tmp_path)
    monkeypatch.setattr(build, "PARTS", {k: v for k, v in build.PARTS.items() if k != "pyinstaller"})  # 自動テストには入っていない
    build.add_licenses()
    made = {f.name: f.read_text(encoding="utf-8", errors="replace") for f in (tmp_path / "licenses").iterdir()}
    assert made["Folica.txt"].startswith("MIT License") and made["Folica.txt"].rstrip().endswith("SOFTWARE."), "MIT の文だけにする"
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in made["LGPL-3.0.txt"] and len(made["LGPL-3.0.txt"]) > 7000
    assert "GNU GENERAL PUBLIC LICENSE" in made["GPL-3.0.txt"] and len(made["GPL-3.0.txt"]) > 34000
    listed = (ROOT / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8").lower()
    missing = [n for n in build.PARTS if n.lower() not in listed and not n.startswith("PySide6_")]
    assert not missing, "配る部品は、一覧にも書く"


def test_site_and_wiki_links_lead_somewhere() -> None:
    site, wiki = ROOT / "docs" / "site", ROOT / "docs" / "wiki"
    page = (site / "index.html").read_text(encoding="utf-8")
    pages = {p.stem: p.read_text(encoding="utf-8") for p in wiki.glob("*.md")}
    linked = set(re.findall(r'Folica/wiki/([^"]+)"', page))
    linked |= {name for text in pages.values() for name in re.findall(r"\]\((?!http)([^)#]+)\)", text)}
    assert linked <= set(pages)
    pictures = set(re.findall(r'"(images/[^"]+)"', page)) | {
        found for text in pages.values() for found in re.findall(r"github\.io/Folica/(images/[^)]+)\)", text)}
    assert pictures and all((site / name).is_file() for name in pictures)
    assert set(pages) - {"Home", "_Sidebar", "_Footer"} <= set(re.findall(r"\]\(([^)]+)\)", pages["_Sidebar"]))
