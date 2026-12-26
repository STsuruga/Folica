"""配布用にまとめる設定と、まとめた後の確かめ方。まとめること自体は scripts/build_app.py で行う。"""

from __future__ import annotations

import json
from importlib.metadata import version
from pathlib import Path

from PIL import Image

import folica
from folica import __main__ as entry
from folica import receive
from folica.model.storage import SUFFIXES
from folica.self_check import run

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


def test_installer_opens_both_the_new_and_the_former_files() -> None:
    text = (ROOT / "packaging" / "folica.iss").read_text(encoding="utf-8-sig")
    assert SUFFIXES == (".fol", ".folica")
    for suffix in SUFFIXES:
        assert f'Subkey: "Software\\Classes\\{suffix}"; ValueType: string; ValueName: ""; ValueData: "Folica.Document"' in text
        assert f'Subkey: "Software\\Classes\\{suffix}\\OpenWithProgids"' in text


def test_installer_tells_graphica_where_folica_is() -> None:
    text = (ROOT / "packaging" / "folica.iss").read_text(encoding="utf-8-sig")
    lines = [line for line in text.splitlines() if r'"Software\Folica\Install"' in line]
    assert [name for name in ("ExePath", "Version", "AddGraph") if any(f'ValueName: "{name}"' in line for line in lines)] == [
        "ExePath", "Version", "AddGraph"]
    note = (ROOT / "docs" / "receive-protocol.md").read_text(encoding="utf-8")
    assert receive.FLAG in note and r"Software\Folica\Install" in note
    assert (receive.RECEIVED, receive.BAD_FILE, receive.NO_ANSWER) == (0, 2, 3), "Graphica と決めた番号"


def test_icon_has_every_size_and_version_is_one() -> None:
    with Image.open(entry.ICON) as icon:
        assert {16, 24, 32, 48, 256} <= {w for w, _h in icon.info["sizes"]}
    assert version("folica") == folica.__version__
