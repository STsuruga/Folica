"""model/ パッケージが PySide6 / shiboken6 等の Qt 部品に依存しないことを検証する。"""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = ROOT / "src" / "folica" / "model"
PARTS_DIR = ROOT / "src" / "folica" / "parts"
FORBIDDEN_PREFIXES = ("PySide6", "shiboken6", "PyQt5", "PyQt6")


def _is_forbidden_module(module_name: str) -> bool:
    root = module_name.split(".", 1)[0]
    return root in FORBIDDEN_PREFIXES


def _collect_model_files() -> list[Path]:
    return sorted([*MODEL_DIR.rglob("*.py"), *PARTS_DIR.rglob("*.py")])


def _collect_model_module_names() -> list[str]:
    names: list[str] = []
    for path in _collect_model_files():
        rel = path.relative_to(ROOT / "src").with_suffix("")
        parts = list(rel.parts)
        if parts[-1] == "__init__":
            parts.pop()
        names.append(".".join(parts))
    return names


def test_model_dir_has_python_files() -> None:
    assert MODEL_DIR.is_dir(), f"model ディレクトリが見つかりません: {MODEL_DIR}"
    assert _collect_model_files(), "model 配下に .py ファイルがありません"


def test_model_ast_has_no_qt_imports() -> None:
    violations: list[str] = []
    for path in _collect_model_files():
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        rel = path.relative_to(ROOT)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if _is_forbidden_module(alias.name):
                        violations.append(f"{rel}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.module and _is_forbidden_module(node.module):
                    violations.append(f"{rel}:{node.lineno}: from {node.module} import ...")
            elif isinstance(node, ast.Call) and node.args:
                func_name = ""
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                if func_name in ("__import__", "import_module"):
                    first_arg = node.args[0]
                    if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
                        if _is_forbidden_module(first_arg.value):
                            violations.append(f"{rel}:{node.lineno}: {func_name}({first_arg.value!r})")
    assert not violations, "model/ に Qt 系の読み込みがあります:\n" + "\n".join(violations)


def test_model_runtime_import_does_not_load_qt() -> None:
    module_names = _collect_model_module_names()
    assert "folica.model" in module_names
    script = (
        "import importlib, sys\n"
        f"modules = {module_names!r}\n"
        "for name in modules:\n"
        "    importlib.import_module(name)\n"
        f"forbidden = {FORBIDDEN_PREFIXES!r}\n"
        "loaded = sorted(\n"
        "    m for m in sys.modules\n"
        "    if m.split('.', 1)[0] in forbidden\n"
        ")\n"
        "if loaded:\n"
        "    print(','.join(loaded))\n"
        "    sys.exit(1)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, (
        f"model のインポートで Qt 系が読み込まれました: stdout={result.stdout!r}, stderr={result.stderr!r}"
    )
