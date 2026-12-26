from __future__ import annotations

import sys

import pytest

from folica.render import locate
from folica.render.locate import GraphicaUnavailable, find_graphica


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
