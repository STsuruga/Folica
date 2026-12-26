"""GitHub が返した「最新の版」を読む(PySide6 に依存しない)。

ここを通ったものだけを、落として実行する。決めた場所の、決めた名前のファイルで、大きさと SHA-256 がそろっていなければ使わない。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

REPOSITORY = "https://github.com/STsuruga/Folica"
LATEST_URL = "https://api.github.com/repos/STsuruga/Folica/releases/latest"
MAX_INSTALLER_BYTES = 1_000_000_000

_VERSION = re.compile(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})", re.ASCII)
_SHA256 = re.compile(r"sha256:([0-9a-f]{64})", re.ASCII)


@dataclass(frozen=True)
class Installer:
    name: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Release:
    version: str  # 例 0.1.2
    notes: str  # 変わったこと(Markdown)
    page: str
    installer: Installer | None  # 確かめられるインストーラーが無ければ None。ページを開いてもらう


def version_numbers(text: str) -> tuple[int, int, int]:
    found = _VERSION.fullmatch(text)
    if found is None:
        raise ValueError(f"版の番号を読めません: {text!r}")
    return int(found[1]), int(found[2]), int(found[3])


def installer_name(version: str) -> str:
    return f"Folica-{version}-setup.exe"


def newer_release(answer: bytes, current: str, *, repository: str = REPOSITORY) -> Release | None:
    """current より新しい版。無ければ None。読めない答えは ValueError。"""
    try:
        data = json.loads(answer)
        tag, body, assets = data["tag_name"], data.get("body") or "", data.get("assets") or []
        numbers = version_numbers(tag)
        if data.get("draft") or data.get("prerelease") or numbers <= version_numbers(current):
            return None
        version = ".".join(map(str, numbers))
        installer = next((i for a in assets if (i := _installer(a, tag, version, repository)) is not None), None)
        return Release(version, _changes(body), f"{repository}/releases/tag/{tag}", installer)
    except (KeyError, TypeError, AttributeError, RecursionError) as e:
        raise ValueError("GitHub の答えを読めません") from e


def _installer(asset: dict, tag: str, version: str, repository: str) -> Installer | None:
    name, size = installer_name(version), asset.get("size")
    url, digest = f"{repository}/releases/download/{tag}/{name}", _SHA256.fullmatch(asset.get("digest") or "")
    if asset.get("name") != name or asset.get("browser_download_url") != url or digest is None:
        return None
    if type(size) is not int or not 0 < size <= MAX_INSTALLER_BYTES:
        return None
    return Installer(name, url, size, digest[1])


def _changes(body: str) -> str:
    """変わったことだけ。その後ろの「入れ方」などは、Folica の中から更新する人には要らない。"""
    lines = body.replace("\r\n", "\n").split("\n")
    end = next((i for i, line in enumerate(lines) if line.startswith("## 入れ方")), len(lines))
    return "\n".join(lines[:end]).strip()
