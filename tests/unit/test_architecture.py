"""Architecture guards for spec principle P3 (ports and adapters).

- Only schemamap.adapters may import database drivers, Neo4j, graph libraries or model clients.
- Dependencies point inward: core <- ports <- offline <- cli; adapters use ports and core only.
"""

import ast
from pathlib import Path

import pytest

PACKAGE_DIR = Path(__file__).resolve().parents[2] / "src" / "schemamap"

# Third-party modules that only schemamap.adapters may import.
TECHNOLOGY_MODULES = frozenset(
    {
        "sqlalchemy",
        "psycopg",
        "psycopg2",
        "pymysql",
        "neo4j",
        "networkx",
        "ollama",
        "httpx",
        "requests",
        "testcontainers",
    }
)

# schemamap sub-packages that each layer must not import.
FORBIDDEN_LAYERS = {
    "core": {"ports", "adapters", "offline", "cli"},
    "ports": {"adapters", "offline", "cli"},
    "adapters": {"offline", "cli"},
    "offline": {"adapters", "cli"},
}


def imported_modules(source: str, module: str, is_package: bool) -> set[str]:
    """Absolute dotted names imported by `source`, the code of module `module`.

    `from x import y` yields both `x` and `x.y`, because `y` may be a sub-module.
    """
    base = module.split(".") if is_package else module.split(".")[:-1]
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                prefix = ".".join(base[: len(base) - node.level + 1])
                parent = f"{prefix}.{node.module}" if node.module else prefix
            else:
                parent = node.module
            if node.module:
                found.add(parent)
            found.update(f"{parent}.{alias.name}" for alias in node.names)
    return found


def layer_of(name: str) -> str | None:
    parts = name.split(".")
    return parts[1] if parts[0] == "schemamap" and len(parts) > 1 else None


def package_modules() -> list[tuple[Path, str, bool]]:
    modules = []
    for path in sorted(PACKAGE_DIR.rglob("*.py")):
        parts = path.relative_to(PACKAGE_DIR.parent).with_suffix("").parts
        is_package = parts[-1] == "__init__"
        if is_package:
            parts = parts[:-1]
        modules.append((path, ".".join(parts), is_package))
    return modules


MODULES = package_modules()


def test_every_layer_exists():
    assert {layer_of(m) for _, m, _ in MODULES} >= {"core", "ports", "adapters", "offline", "cli"}


@pytest.mark.parametrize(("path", "module", "is_package"), MODULES, ids=[m for _, m, _ in MODULES])
def test_layer_rules(path: Path, module: str, is_package: bool):
    layer = layer_of(module)
    imports = imported_modules(path.read_text(encoding="utf-8"), module, is_package)
    problems = []
    if layer != "adapters":
        problems += [
            f"imports technology module {name!r} (only schemamap.adapters may)"
            for name in sorted(imports)
            if name.split(".")[0] in TECHNOLOGY_MODULES
        ]
    forbidden = FORBIDDEN_LAYERS.get(layer, set())
    problems += [
        f"imports schemamap.{layer_of(name)} via {name!r}"
        for name in sorted(imports)
        if layer_of(name) in forbidden
    ]
    assert not problems, f"{module}: " + "; ".join(problems)


def test_guard_resolves_absolute_and_relative_imports():
    source = (
        "import sqlalchemy.orm\n"
        "from neo4j import GraphDatabase\n"
        "from ..adapters.graph import memory_store\n"
        "from . import model\n"
    )
    found = imported_modules(source, "schemamap.core.merge", is_package=False)
    assert {
        "sqlalchemy.orm",
        "neo4j",
        "schemamap.adapters.graph",
        "schemamap.core.model",
    } <= found

    found = imported_modules("from .model import Catalog\n", "schemamap.core", is_package=True)
    assert "schemamap.core.model" in found
