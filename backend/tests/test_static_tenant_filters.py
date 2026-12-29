"""Static guard: tenant-scoped calls must pass tenant_id."""

from __future__ import annotations

import ast
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "app"


def _tenant_scoped_function_names() -> set[str]:
    names: set[str] = set()
    for path in APP_DIR.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = node.args
                all_args = list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs)
                defaults = list(args.defaults) + list(args.kw_defaults)
                # Match each argument to its default (defaults are right-aligned).
                arg_names = [arg.arg for arg in all_args]
                default_count = len(defaults)
                for index, name in enumerate(arg_names):
                    if name == "tenant_id":
                        has_default = index >= len(arg_names) - default_count
                        if not has_default:
                            names.add(node.name)
    return names


def _call_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def test_tenant_scoped_calls_pass_tenant_id():
    scoped = _tenant_scoped_function_names()
    missing: list[str] = []
    for path in APP_DIR.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = _call_name(node)
                if name in scoped:
                    if not any(kw.arg == "tenant_id" for kw in node.keywords):
                        missing.append(f"{path}:{node.lineno} {name}()")
    assert not missing, "Missing tenant_id in calls:\n" + "\n".join(missing)
