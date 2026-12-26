"""GitHub の答えの読み方(model/update_info.py)。"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from folica.model.update_info import REPOSITORY, Installer, newer_release

SHA = "ab" * 32
NAME = "Folica-0.2.0-setup.exe"
URL = f"{REPOSITORY}/releases/download/v0.2.0/{NAME}"
ASSET = {"name": NAME, "browser_download_url": URL, "size": 45_000_000, "digest": f"sha256:{SHA}"}


def _answer(**changes: object) -> bytes:
    usual = {"tag_name": "v0.2.0", "draft": False, "prerelease": False, "body": "- 直した", "assets": [ASSET]}
    return json.dumps({**usual, **changes}).encode()


def test_newer_version_is_read() -> None:
    found = newer_release(_answer(body="- 直した\r\n- 足した\r\n\r\n## 入れ方\r\n\r\n1. 落とす"), "0.1.9")
    assert found is not None and found.version == "0.2.0" and found.notes == "- 直した\n- 足した"
    assert found.page == f"{REPOSITORY}/releases/tag/v0.2.0"
    assert found.installer == Installer(NAME, URL, 45_000_000, SHA)
    assert replace(found, notes="") == newer_release(_answer(body=None), "0.1.9")


@pytest.mark.parametrize(("current", "newer"), [("0.2.0", False), ("0.2.1", False), ("0.10.0", False), ("1.0.0", False), ("0.1.10", True)])
def test_versions_are_compared_as_numbers(current: str, newer: bool) -> None:
    assert (newer_release(_answer(), current) is not None) is newer


def test_drafts_and_trial_versions_are_not_told() -> None:
    assert newer_release(_answer(draft=True), "0.1.0") is None
    assert newer_release(_answer(prerelease=True), "0.1.0") is None


@pytest.mark.parametrize(
    "asset",
    [
        {**ASSET, "browser_download_url": f"https://example.com/{NAME}"},
        {**ASSET, "browser_download_url": f"{REPOSITORY}/releases/download/v0.1.0/{NAME}"},
        {**ASSET, "name": "Folica-0.3.0-setup.exe"}, {**ASSET, "name": "..\\evil.exe"},
        {**ASSET, "digest": None}, {**ASSET, "digest": "sha256:12"}, {**ASSET, "digest": f"md5:{SHA}"},
        {**ASSET, "size": 0}, {**ASSET, "size": 10**12}, {**ASSET, "size": "9"}, {**ASSET, "size": True},
    ],
)
def test_an_installer_that_cannot_be_verified_is_not_offered(asset: dict) -> None:
    found = newer_release(_answer(assets=[asset]), "0.1.0")
    assert found is not None and found.installer is None


@pytest.mark.parametrize(
    "answer",
    [b"", b"<html>", b"[]", b"null", b"\xff\xfe", b"{}", _answer(tag_name="latest"), _answer(tag_name="v1.2"), _answer(tag_name=None),
     _answer(tag_name="v0.2.0/../x"), _answer(assets=["x"]), _answer(assets=3), _answer(body=["x"]),
     _answer(assets=[{**ASSET, "digest": 5}])],
)
def test_strange_answers_are_refused(answer: bytes) -> None:
    with pytest.raises(ValueError):
        newer_release(answer, "0.1.0")
