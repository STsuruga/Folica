from __future__ import annotations

import sys

import pytest

from folica.render import locate
from folica.render.locate import GraphicaUnavailable, editor_command, find_graphica


@pytest.fixture(autouse=True)
def _no_source(monkeypatch):
    monkeypatch.delenv(locate.SOURCE_ENV, raising=False)


def _registry(exe, *, hive="HKCU", version="2.12.0", installed="2.12.0"):
    values = {(hive, locate._INSTALL_KEY, "ExePath"): str(exe), (hive, locate._INSTALL_KEY, "Version"): version,
              (hive, locate._UNINSTALL_KEY, "DisplayVersion"): installed}
    return lambda *key: values.get(key)


@pytest.mark.parametrize("hive", ["HKCU", "HKLM"])
def test_registered_graphica_is_used(tmp_path, hive) -> None:
    exe = tmp_path / "Graphica.exe"
    exe.touch()
    assert find_graphica(_registry(exe, hive=hive)) == (str(exe),)


def test_old_graphica_without_the_mark_is_never_started() -> None:
    old = {("HKCU", locate._UNINSTALL_KEY, "DisplayVersion"): "2.11.0"}
    with pytest.raises(GraphicaUnavailable, match="見つかりません"):
        find_graphica(lambda *key: old.get(key))


def test_a_leftover_mark_after_going_back_to_an_old_version_is_not_trusted(tmp_path) -> None:
    exe = tmp_path / "Graphica.exe"
    exe.touch()
    with pytest.raises(GraphicaUnavailable, match="入れ直して"):
        find_graphica(_registry(exe, installed="2.11.0"))
    with pytest.raises(GraphicaUnavailable, match="入れ直して"):
        find_graphica(_registry(tmp_path / "無い.exe"))


def test_source_folder_for_development(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv(locate.SOURCE_ENV, str(tmp_path))
    with pytest.raises(GraphicaUnavailable):
        find_graphica(lambda *_: None)
    (tmp_path / "main.py").touch()
    assert find_graphica(lambda *_: None) == (sys.executable, str(tmp_path / "main.py"))


def test_reading_the_real_registry_does_not_fail() -> None:
    assert locate._read_registry("HKCU", r"Software\Folica\NoSuchKey", "x") is None


def test_editor_command_prefers_source_env_then_hkcu_then_hklm_then_none(tmp_path, monkeypatch) -> None:
    target = tmp_path / "sample.gra"
    hkcu_exe = tmp_path / "hkcu_graphica.exe"
    hklm_exe = tmp_path / "hklm_graphica.exe"
    hkcu_exe.touch()
    hklm_exe.touch()

    # どちらも無ければ None(関連付けで開く)
    assert editor_command(target, lambda *_: None) is None

    # 古い版(Version 登録なし・DisplayVersion 違い)でも ExePath があれば開ける
    hklm_only = {("HKLM", locate._INSTALL_KEY, "ExePath"): str(hklm_exe)}
    assert editor_command(target, lambda *k: hklm_only.get(k)) == (str(hklm_exe), str(target))

    both = {
        ("HKCU", locate._INSTALL_KEY, "ExePath"): str(hkcu_exe),
        ("HKLM", locate._INSTALL_KEY, "ExePath"): str(hklm_exe),
    }
    assert editor_command(target, lambda *k: both.get(k)) == (str(hkcu_exe), str(target))

    # HKCU の実行ファイルが消えていれば HKLM を使う
    missing_hkcu = {
        ("HKCU", locate._INSTALL_KEY, "ExePath"): str(tmp_path / "missing.exe"),
        ("HKLM", locate._INSTALL_KEY, "ExePath"): str(hklm_exe),
    }
    assert editor_command(target, lambda *k: missing_hkcu.get(k)) == (str(hklm_exe), str(target))

    # FOLICA_GRAPHICA に main.py があれば最優先
    src_dir = tmp_path / "src_graphica"
    src_dir.mkdir()
    monkeypatch.setenv(locate.SOURCE_ENV, str(src_dir))
    assert editor_command(target, lambda *_: None) is None
    main_py = src_dir / "main.py"
    main_py.touch()
    assert editor_command(target, lambda *k: both.get(k)) == (sys.executable, str(main_py), str(target))


def test_development_exe_can_be_used(tmp_path, monkeypatch) -> None:
    exe = tmp_path / "Graphica.exe"
    monkeypatch.setenv(locate.SOURCE_ENV, str(exe))
    with pytest.raises(GraphicaUnavailable):
        find_graphica(lambda *_: None)
    exe.touch()
    assert find_graphica(lambda *_: None) == (str(exe),)
    assert editor_command("a.gra", lambda *_: None) == (str(exe), "a.gra")


def test_bundled_folica_never_starts_itself_as_python(tmp_path, monkeypatch) -> None:
    (tmp_path / "main.py").touch()
    monkeypatch.setenv(locate.SOURCE_ENV, str(tmp_path))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    with pytest.raises(GraphicaUnavailable):
        find_graphica(lambda *_: None)
    assert editor_command("a.gra", lambda *_: None) is None
