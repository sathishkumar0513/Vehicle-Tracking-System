"""Static guard: repository and service calls must pass tenant_id."""

from __future__ import annotations

import ast
import re
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "app"


def _module_name(path: Path) -> str:
    relative = path.relative_to(APP_DIR).with_suffix("")
    return "app." + ".".join(relative.parts)


def _scoped_functions() -> dict[tuple[str, str], int | None]:
    scoped: dict[tuple[str, str], int | None] = {}
    for base in (APP_DIR / "repositories", APP_DIR / "services"):
        for path in base.rglob("*.py"):
            module = _module_name(path)
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    args = node.args
                    positional = list(args.posonlyargs) + list(args.args)
                    kwonly = list(args.kwonlyargs)
                    defaults = list(args.defaults)
                    kw_defaults = list(args.kw_defaults)
                    for index, arg in enumerate(positional):
                        if arg.arg == "tenant_id":
                            default_for = positional[-len(defaults):] if defaults else []
                            has_default = arg in default_for
                            if not has_default:
                                scoped[(module, node.name)] = index
                    for index, arg in enumerate(kwonly):
                        if arg.arg == "tenant_id":
                            has_default = index < len(kw_defaults) and kw_defaults[index] is not None
                            if not has_default:
                                scoped[(module, node.name)] = None
    return scoped


def _import_map(tree: ast.Module) -> dict[str, tuple[str, str | None]]:
    result: dict[str, tuple[str, str | None]] = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                result[alias.asname or alias.name.split(".")[-1]] = (alias.name, None)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            for alias in node.names:
                result[alias.asname or alias.name] = (module, alias.name)
    return result


def _resolve_call(node: ast.Call, imports: dict[str, tuple[str, str | None]]) -> tuple[str, str] | None:
    if isinstance(node.func, ast.Name):
        entry = imports.get(node.func.id)
        if entry is None:
            return None
        module, imported = entry
        if imported is None:
            return None
        return module, imported
    if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
        entry = imports.get(node.func.value.id)
        if entry is None:
            return None
        module, imported = entry
        if imported is not None:
            return None
        return module, node.func.attr
    return None


def test_tenant_scoped_calls_pass_tenant_id():
    scoped = _scoped_functions()
    missing: list[str] = []

    for path in APP_DIR.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports = _import_map(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                resolved = _resolve_call(node, imports)
                if resolved in scoped:
                    tenant_index = scoped[resolved]
                    has_keyword = any(kw.arg == "tenant_id" for kw in node.keywords)
                    has_positional = tenant_index is not None and len(node.args) > tenant_index
                    if not (has_keyword or has_positional):
                        missing.append(f"{path}:{node.lineno} {resolved[1]}()")

    # Raw SQL strings in services and repositories must include tenant_id
    # when they read or write a tenant-scoped table.
    for path in list((APP_DIR / "services").rglob("*.py")) + list((APP_DIR / "repositories").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func_name = None
            if isinstance(node.func, ast.Name):
                func_name = node.func.id
            elif isinstance(node.func, ast.Attribute):
                func_name = node.func.attr
            if func_name not in {"text", "execute"}:
                continue
            for arg in list(node.args) + [kw.value for kw in node.keywords]:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    sql = arg.value
                    if re.search(r"\b(SELECT|INSERT|UPDATE|DELETE)\b", sql, re.I) and re.search(r"\bFROM\b", sql, re.I):
                        match = re.search(r"\bFROM\s+([A-Za-z_][\w]*)", sql, re.I)
                        if match and not match.group(1).lower().startswith("app_"):
                            if not re.search(r"tenant_id", sql, re.I):
                                missing.append(f"{path}:{node.lineno} raw SQL missing tenant_id")

    assert not missing, "Missing tenant_id in calls:\n" + "\n".join(missing)
