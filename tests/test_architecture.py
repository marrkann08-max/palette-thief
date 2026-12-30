"""The package's layering, checked from the source: which modules may import which, and how long a module may grow.

The rules are the ones docs/ARCHITECTURE.md describes. Imports are read with ``ast``, so nothing is imported to
check them, and an import inside a function (a lazy one) counts as well as one at the top of a file.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

import palette_thief

# The package being tested: src/palette_thief in a checkout, or the installed copy when CI runs the tests against a
# built wheel or sdist away from the source, so its layering is checked too.
PKG = Path(palette_thief.__file__).resolve().parent
MAX_LINES = 800

# What each module of palette_thief.core may import from the others (at any depth: the order is a layering, from
# the colour maths at the bottom to repainting at the top). colourspace, for one, needs nothing else in core.
CORE_LAYERS = {
    "colourspace": set(),
    "filtering": set(),
    "transport": set(),
    "validation": set(),
    "bands": set(),
    "difference": {"colourspace"},
    "sampling": {"colourspace", "filtering", "validation"},
    "clustering": {"colourspace", "sampling"},
    "regions": {"clustering", "sampling"},
    "matching": {"transport"},
    "recolour": {"bands", "clustering", "colourspace", "filtering", "matching", "regions", "sampling", "validation"},
}
# Outside core, core may import errors at the top of a file, and these only inside a function, where they are
# needed (they import core themselves, or are optional parts). Never input/output, the command line or the app.
CORE_LAZY = {"errors", "wide", "plugins", "plans", "api", "metrics", "temporal", "dither"}


def _module_name(path: Path) -> str:
    parts = ["palette_thief", *path.relative_to(PKG).with_suffix("").parts]
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _is_package(path: Path) -> bool:
    return path.name == "__init__.py"


def _exists(name: str) -> bool:
    rel = Path(*name.split(".")[1:])
    return (PKG / rel).with_suffix(".py").exists() or (PKG / rel / "__init__.py").exists()


def _imports(path: Path) -> list[tuple[str, bool]]:
    """Every module ``path`` imports, as (dotted name, at module level?)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    here = _module_name(path).split(".")
    package = here if _is_package(path) else here[:-1]
    top = {id(n) for n in tree.body}
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [(a.name, id(node) in top) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[:len(package) - node.level + 1]
                mod = ".".join(base + ([node.module] if node.module else []))
            else:
                mod = node.module or ""
            # ``from . import dither`` imports a module; ``from .core import kmeans`` imports from one.
            subs = [f"{mod}.{a.name}" for a in node.names if _exists(f"{mod}.{a.name}")]
            out += [(s, id(node) in top) for s in subs] or [(mod, id(node) in top)]
    return out


FILES = sorted(PKG.rglob("*.py"))
INTERNAL = {path: [(m, t) for m, t in _imports(path) if m.split(".")[0] == "palette_thief"] for path in FILES}
CORE = [p for p in FILES if p.parent.name == "core" and not _is_package(p)]


def test_core_is_split_into_the_listed_modules():
    assert {p.stem for p in CORE} == set(CORE_LAYERS)


@pytest.mark.parametrize("path", CORE, ids=lambda p: p.stem)
def test_core_modules_import_only_lower_layers(path):
    allowed = CORE_LAYERS[path.stem]
    for mod, top in INTERNAL[path]:
        parts = mod.split(".")
        if parts[:2] == ["palette_thief", "core"]:
            assert len(parts) == 3 and parts[2] in allowed, f"core.{path.stem} must not import {mod}"
        else:
            name = parts[1] if len(parts) > 1 else "palette_thief"
            assert name in CORE_LAZY, f"core.{path.stem} must not import {mod}"
            assert name == "errors" or not top, f"core.{path.stem} may import {mod} only inside a function"


@pytest.mark.parametrize("path", CORE, ids=lambda p: p.stem)
def test_core_needs_only_numpy_and_the_standard_library(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
            [node.module] if isinstance(node, ast.ImportFrom) and not node.level and node.module else []
        for name in names:
            root = name.split(".")[0]
            assert root == "numpy" or root in sys.stdlib_module_names, f"core.{path.stem} imports {name}"


def test_nothing_imports_the_command_line():
    for path, imports in INTERNAL.items():
        if path.name != "__main__.py":
            assert "palette_thief.cli" not in {m for m, _ in imports}, f"{path.name} imports the command line"


def test_module_level_imports_have_no_cycles():
    graph = {_module_name(p): {m for m, top in INTERNAL[p] if top} for p in FILES}
    state: dict[str, int] = {}

    def visit(node: str, trail: list[str]) -> None:
        if state.get(node) == 2:
            return
        assert state.get(node) != 1, "import cycle: " + " -> ".join(trail[trail.index(node):] + [node])
        state[node] = 1
        for nxt in sorted(graph.get(node, ())):
            visit(nxt, trail + [node])
        state[node] = 2

    for node in sorted(graph):
        visit(node, [])


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(PKG)))
def test_no_module_is_too_long(path):
    lines = len(path.read_text(encoding="utf-8").splitlines())
    assert lines <= MAX_LINES, f"{path.relative_to(PKG)} has {lines} lines; split it (the limit is {MAX_LINES})"
