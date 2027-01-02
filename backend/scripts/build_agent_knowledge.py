"""Regenerate the bundled knowledge snapshot used by MultiCloudApp Intelligence.

Run from the repository root or backend directory::

    backend/.venv/Scripts/python.exe backend/scripts/build_agent_knowledge.py

The generated ``backend/app/agent/data/knowledge_snapshot.json`` is bundled into
the application image so the deployed service (which has no repository checkout)
can answer with grounded citations. The snapshot contains documentation text,
registered HTTP routes, database schema names, configuration field/env names
(never secret values), the capability registry definitions, the FAQ and test
definition counts.

Regenerate this file whenever docs, routes, schema, configuration fields, FAQ or
capability definitions change; the capability registry reports the snapshot
generation date alongside live configuration/operational probes.
"""

from __future__ import annotations

import argparse
import ast
import base64
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

OUTPUT_PATH = BACKEND_DIR / "app" / "agent" / "data" / "knowledge_snapshot.json"
MAX_DOC_CHARS = 30000

_SKIP_DIRS = {
    ".git",
    ".github",
    ".venv",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "node_modules",
    "dist",
    "__pycache__",
    "playwright-report",
    "test-results",
    "coverage",
    ".vite",
    "agent-workspaces",
}
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _relative(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def _walk_files() -> list[Path]:
    found: list[Path] = []
    for path in sorted(REPO_ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(REPO_ROOT).parts
        if any(part in _SKIP_DIRS for part in rel_parts):
            continue
        if path.suffix in {".pyc", ".pyo", ".log"}:
            continue
        found.append(path)
    return found


def _clean_doc(text: str) -> str:
    cleaned = _CONTROL_CHARS.sub("", text or "").replace("\r\n", "\n").replace("\r", "\n")
    cleaned = re.sub(r"\n{4,}", "\n\n\n", cleaned).strip()
    return cleaned[:MAX_DOC_CHARS]


def _doc_title(text: str, fallback: str) -> str:
    for line in (text or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()[:160]
    return fallback


def _load_docs() -> list[dict[str, Any]]:
    candidates: list[Path] = []
    readme = REPO_ROOT / "README.md"
    if readme.is_file():
        candidates.append(readme)
    docs_dir = REPO_ROOT / "docs"
    if docs_dir.is_dir():
        candidates.extend(sorted(path for path in docs_dir.glob("*.md") if path.is_file()))
    docs: list[dict[str, Any]] = []
    for path in candidates:
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        text = _clean_doc(raw)
        if not text:
            continue
        docs.append({"path": _relative(path), "title": _doc_title(text, path.stem), "text": text})
    return docs


def _load_routes() -> list[dict[str, Any]]:
    """Build the app factory with an in-memory test config and read its URL map."""

    from app import create_app
    from app.config import Settings

    settings = Settings(
        environment="testing",
        testing=True,
        secret_key="snapshot-generator-not-a-secret",
        credential_master_key=base64.b64encode(b"k" * 32).decode(),
        database_url="sqlite+pysqlite:///:memory:",
        auto_create_schema=False,
        rate_limit_enabled=False,
        dev_auth_enabled=False,
        demo_mode_enabled=True,
        frontend_url="http://localhost:5000",
        backend_url="http://localhost:5000",
        cors_origins=["http://localhost:5173"],
        cookie_secure=False,
        cookie_samesite="Lax",
        trust_proxy=False,
    )
    app = create_app(settings)
    rows: list[dict[str, Any]] = []
    for rule in sorted(app.url_map.iter_rules(), key=lambda item: (str(item.rule), item.endpoint)):
        if rule.endpoint == "static":
            continue
        methods = sorted(method for method in (rule.methods or set()) if method not in {"HEAD", "OPTIONS"})
        if not methods:
            continue
        rows.append(
            {
                "rule": str(rule.rule),
                "methods": methods,
                "endpoint": str(rule.endpoint),
            }
        )
    return rows


def _load_tables() -> list[dict[str, Any]]:
    from app.models import Base

    tables: list[dict[str, Any]] = []
    for name in sorted(Base.metadata.tables):
        table = Base.metadata.tables[name]
        tables.append(
            {
                "name": name,
                "columns": [str(column.name) for column in table.columns],
            }
        )
    return tables


def _display_default(node: ast.AST | None) -> str:
    if node is None:
        return "required"
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "field":
        for keyword in node.keywords:
            if keyword.arg == "default_factory":
                source = ast.unparse(keyword.value)
                if "list" in source:
                    return "[]"
                if "dict" in source:
                    return "{}"
                return "<factory>"
        return "None"
    try:
        value = ast.literal_eval(node)
    except (ValueError, SyntaxError, TypeError):
        return f"<{type(node).__name__}>"
    rendered = repr(value)
    return rendered if len(rendered) <= 60 else rendered[:57] + "..."


def _load_config_fields() -> list[dict[str, Any]]:
    path = BACKEND_DIR / "app" / "config.py"
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)

    defaults: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "Settings":
            for statement in node.body:
                if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
                    defaults[statement.target.id] = _display_default(statement.value)

    env_map: dict[str, list[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "from_env":
            for call in ast.walk(node):
                if not isinstance(call, ast.Call):
                    continue
                for keyword in call.keywords:
                    if keyword.arg is None or keyword.arg not in defaults:
                        continue
                    env_names = [
                        literal.value
                        for literal in ast.walk(keyword.value)
                        if isinstance(literal, ast.Constant)
                        and isinstance(literal.value, str)
                        and re.fullmatch(r"[A-Z][A-Z0-9_]{2,}", literal.value)
                    ]
                    if env_names:
                        env_map[keyword.arg] = sorted(set(env_names))

    rows: list[dict[str, Any]] = []
    for field_name, default_display in defaults.items():
        env_names = env_map.get(field_name, [])
        if env_names:
            for env_name in env_names:
                rows.append({"field": field_name, "env": env_name, "default_display": default_display})
        else:
            rows.append({"field": field_name, "env": "(derived/default)", "default_display": default_display})
    # Deduplicate aliases (same env mapped twice) while keeping deterministic order.
    unique: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        unique[(row["env"], row["field"])] = row
    return sorted(unique.values(), key=lambda item: (item["env"], item["field"]))


def _count_test_definitions() -> dict[str, int]:
    counts: dict[str, int] = {}
    backend_tests = BACKEND_DIR / "tests"
    if backend_tests.is_dir():
        for path in sorted(backend_tests.glob("test_*.py")):
            text = path.read_text(encoding="utf-8", errors="replace")
            counts[_relative(path)] = len(re.findall(r"(?m)^\s*(?:async\s+)?def test_", text))
    frontend_tests = REPO_ROOT / "frontend" / "src" / "test"
    if frontend_tests.is_dir():
        for path in sorted(frontend_tests.glob("*.test.*")):
            text = path.read_text(encoding="utf-8", errors="replace")
            counts[_relative(path)] = len(re.findall(r"\b(?:it|test)\(\s*['\"`]", text))
    e2e_dir = REPO_ROOT / "frontend" / "e2e"
    if e2e_dir.is_dir():
        for path in sorted(e2e_dir.glob("*.spec.ts")):
            text = path.read_text(encoding="utf-8", errors="replace")
            counts[_relative(path)] = len(re.findall(r"\btest\(\s*['\"`]", text))
    return dict(sorted(counts.items()))


def _repo_lists(files: list[Path]) -> dict[str, list[str]]:
    all_files = [_relative(path) for path in files]
    code_suffixes = (".py", ".ts", ".tsx", ".js", ".jsx", ".css", ".sh", ".yml", ".yaml", ".toml")
    source_files = [
        rel
        for rel in all_files
        if rel.endswith(code_suffixes)
        and (
            rel.startswith("backend/app/")
            or rel.startswith("backend/scripts/")
            or rel.startswith("backend/migrations/")
            or rel.startswith("frontend/src/")
            or rel in {"render.yaml", "Dockerfile", "docker-compose.yml"}
        )
        and "/test/" not in f"/{rel}"
        and not rel.endswith((".test.ts", ".test.tsx"))
    ]
    test_files = [
        rel
        for rel in all_files
        if rel.startswith("backend/tests/")
        or rel.startswith("frontend/src/test/")
        or rel.startswith("frontend/e2e/")
    ]
    frontend_files = [rel for rel in all_files if rel.startswith("frontend/src/") or rel.startswith("frontend/e2e/")]
    return {
        "files": all_files,
        "source_files": sorted(source_files),
        "test_files": sorted(test_files),
        "frontend_files": sorted(frontend_files),
    }


def build_snapshot() -> dict[str, Any]:
    from app.agent.faq import FAQ_CATEGORIES, FAQ_ENTRIES
    from app.agent.registry import CAPABILITIES
    from app.policies import CATALOG_VERSION
    from app.version import APP_VERSION

    now = datetime.now(timezone.utc)
    files = _walk_files()
    return {
        "schema_version": 1,
        "generated_on": now.date().isoformat(),
        "generated_at": now.isoformat(),
        "generator": "backend/scripts/build_agent_knowledge.py",
        "source": "bundled_snapshot",
        "app_version": APP_VERSION,
        "catalog_version": CATALOG_VERSION,
        "docs": _load_docs(),
        "routes": _load_routes(),
        "tables": _load_tables(),
        "config": _load_config_fields(),
        "capabilities": [entry.as_dict() for entry in CAPABILITIES],
        "faq_categories": list(FAQ_CATEGORIES),
        "faq": [dict(entry) for entry in FAQ_ENTRIES],
        "test_counts": _count_test_definitions(),
        "repo": _repo_lists(files),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the MultiCloudApp Intelligence knowledge snapshot.")
    parser.add_argument("--check", action="store_true", help="Fail if the checked-in snapshot differs from a fresh build.")
    args = parser.parse_args()

    snapshot = build_snapshot()
    rendered = json.dumps(snapshot, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if args.check:
        existing = OUTPUT_PATH.read_text(encoding="utf-8") if OUTPUT_PATH.is_file() else ""
        if existing != rendered:
            print("Knowledge snapshot is out of date. Run backend/scripts/build_agent_knowledge.py")
            return 1
        print("Knowledge snapshot is up to date.")
        return 0
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(rendered, encoding="utf-8", newline="\n")
    print(
        "Wrote {path} ({size} bytes): {docs} docs, {routes} routes, {tables} tables, "
        "{config} config entries, {caps} capabilities, {faq} FAQ entries".format(
            path=_relative(OUTPUT_PATH),
            size=len(rendered.encode("utf-8")),
            docs=len(snapshot["docs"]),
            routes=len(snapshot["routes"]),
            tables=len(snapshot["tables"]),
            config=len(snapshot["config"]),
            caps=len(snapshot["capabilities"]),
            faq=len(snapshot["faq"]),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
