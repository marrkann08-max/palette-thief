"""The public API, written down, so a breaking change can't slip into a release by accident.

    python tools/api_snapshot.py              # compare the code with tests/api/snapshot.json; exit 1 on a breaking change
    python tools/api_snapshot.py --update     # record the current API (after an intended change)
    python tools/api_snapshot.py --dump F     # write the API of whichever palette_thief is importable to F
    python tools/api_snapshot.py --old F      # compare the current API with one dumped from another version (a release)

Three surfaces are recorded: the Python package (every name in ``__all__``, with each function's parameters,
their kinds and defaults, and each class's public methods), the command line (every subcommand and its options)
and the JavaScript module (every export of js/src/palette.js, with its parameters, read from the lib/ modules it
re-exports them from).

A change is breaking when code that worked before stops working: a name, subcommand or option removed, a
parameter removed or renamed, a parameter that could be passed by name no longer can, a new parameter without
a default, or a default changed (old calls now do something else). Adding things is not breaking.
"""
from __future__ import annotations

import argparse
import inspect
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = ROOT / "tests" / "api" / "snapshot.json"
JS_ENTRY = ROOT / "js" / "src" / "palette.js"


def _default(p: inspect.Parameter):
    if p.default is inspect.Parameter.empty:
        return None
    return {"value": repr(p.default)}


def _signature(fn) -> list[dict]:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return []
    return [{"name": p.name, "kind": p.kind.name, "default": _default(p)} for p in sig.parameters.values()]


def python_api() -> dict:
    import palette_thief

    out = {}
    for name in sorted(palette_thief.__all__):
        obj = getattr(palette_thief, name)
        if inspect.isclass(obj):
            methods = {m: _signature(getattr(obj, m)) for m in sorted(vars(obj)) if not m.startswith("_") and callable(getattr(obj, m))}
            out[name] = {"type": "class", "init": _signature(obj), "methods": methods}
        elif callable(obj):
            out[name] = {"type": "function", "params": _signature(obj)}
        else:
            out[name] = {"type": "value"}
    return out


def cli_api() -> dict:
    from palette_thief import cli

    parser = cli.build_parser() if hasattr(cli, "build_parser") else None
    if parser is None:
        return {}
    out = {}
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in sorted(action.choices.items()):
                opts = sorted(s for a in sub._actions for s in a.option_strings if s.startswith("--"))
                positional = [a.dest for a in sub._actions if not a.option_strings]
                out[name] = {"options": opts, "positional": positional}
    return out


def js_source(entry: Path = JS_ENTRY) -> str:
    """The JavaScript module's public definitions as one text, as if it were a single file.

    palette.js re-exports its public names (``export { a, b } from "./lib/x.js";``) from modules that also export
    internal helpers to each other. This joins those modules with ``export`` kept only on the definitions of the
    re-exported names, so ``^export function`` / ``^export const`` find exactly the public API, with its parameters.
    """
    code = entry.read_text(encoding="utf-8")
    modules: dict[Path, set[str]] = {}
    for names, rel in re.findall(r'^export \{([^}]*)\} from "(\./[^"]+)";', code, re.M):
        listed = {n.strip() for n in names.split(",") if n.strip()}
        if any(" " in n for n in listed):
            raise ValueError(f"{entry.name}: renamed re-exports ('as') are not supported: {names}")
        modules.setdefault((entry.parent / rel).resolve(), set()).update(listed)
    parts = [re.sub(r'^export \{[^}]*\} from "[^"]+";\n?', "", code, flags=re.M)]
    definition = re.compile(r"^export ((?:async )?(?:function|const|let) (\w+))", re.M)
    for path, public in modules.items():
        text = path.read_text(encoding="utf-8")
        missing = public - {m.group(2) for m in definition.finditer(text)}
        if missing:
            raise ValueError(f"{entry.name} re-exports {sorted(missing)} from {path.name}, which does not define them")
        parts.append(definition.sub(lambda m, public=public: m.group(0) if m.group(2) in public else m.group(1), text))
    return "\n".join(parts)


def js_api() -> dict:
    if not JS_ENTRY.exists():
        return {}
    code = js_source()
    out = {}
    for m in re.finditer(r"^export (?:async )?function (\w+)\(([^)]*)\)", code, re.M):
        params = []
        depth, cur = 0, ""
        for ch in m.group(2) + ",":       # split on top-level commas only (options objects have their own)
            depth += ch in "{[(" and 1 or 0
            depth -= ch in "}])" and 1 or 0
            if ch == "," and depth == 0:
                if cur.strip():
                    params.append(cur.strip())
                cur = ""
            else:
                cur += ch
        out[m.group(1)] = {"type": "function", "params": [
            {"name": p.split("=")[0].strip() if not p.startswith("{") else "{options}",
             "default": None if "=" not in p or p.startswith("{") else {"value": p.split("=", 1)[1].strip()},
             "options": sorted(re.findall(r"(\w+)\s*=", p)) if p.startswith("{") else None}
            for p in params]}
    for m in re.finditer(r"^export const (\w+)", code, re.M):
        out[m.group(1)] = {"type": "value"}
    return dict(sorted(out.items()))


def snapshot() -> dict:
    return {"python": python_api(), "cli": cli_api(), "javascript": js_api()}


def _params_breaks(where: str, old: list[dict], new: list[dict]) -> list[str]:
    out = []
    new_by_name = {p["name"]: p for p in new}
    for i, p in enumerate(old):
        if p["name"] not in new_by_name:
            out.append(f"{where}: parameter '{p['name']}' was removed or renamed")
            continue
        q = new_by_name[p["name"]]
        if p.get("kind") in ("POSITIONAL_OR_KEYWORD", "KEYWORD_ONLY") and q.get("kind") == "POSITIONAL_ONLY":
            out.append(f"{where}: parameter '{p['name']}' can no longer be passed by name")
        if p.get("kind") == "POSITIONAL_OR_KEYWORD" and new.index(q) != i:
            out.append(f"{where}: parameter '{p['name']}' moved from position {i + 1} to {new.index(q) + 1}")
        if p.get("default") != q.get("default"):
            if q.get("default") is None:
                out.append(f"{where}: parameter '{p['name']}' lost its default")
            elif p.get("default") is not None:
                out.append(f"{where}: default of '{p['name']}' changed from {p['default']['value']} to {q['default']['value']}")
        for opt in p.get("options") or []:
            if opt not in (q.get("options") or []):
                out.append(f"{where}: option '{opt}' was removed")
    old_names = {p["name"] for p in old}
    for q in new:
        if q["name"] not in old_names and q.get("default") is None and q.get("kind") not in ("VAR_POSITIONAL", "VAR_KEYWORD") \
                and q["name"] != "{options}":
            out.append(f"{where}: new parameter '{q['name']}' has no default, so old calls fail")
    return out


def breaking(old: dict, new: dict) -> list[str]:
    """Every change from ``old`` to ``new`` that can break code written against ``old``."""
    out = []
    for surface in ("python", "javascript"):
        for name, o in old.get(surface, {}).items():
            n = new.get(surface, {}).get(name)
            where = f"{surface} {name}"
            if n is None:
                out.append(f"{where} was removed")
            elif o["type"] != n["type"]:
                out.append(f"{where} changed from a {o['type']} to a {n['type']}")
            elif o["type"] == "function":
                out += _params_breaks(where, o["params"], n["params"])
            elif o["type"] == "class":
                out += _params_breaks(where, o["init"], n["init"])
                for m, params in o["methods"].items():
                    if m not in n["methods"]:
                        out.append(f"{where}.{m} was removed")
                    else:
                        out += _params_breaks(f"{where}.{m}", params, n["methods"][m])
    for cmd, o in old.get("cli", {}).items():
        n = new.get("cli", {}).get(cmd)
        if n is None:
            out.append(f"command '{cmd}' was removed")
            continue
        out += [f"command '{cmd}': option {opt} was removed" for opt in o["options"] if opt not in n["options"]]
        if o["positional"] != n["positional"][:len(o["positional"])] or len(n["positional"]) > len(o["positional"]):
            out.append(f"command '{cmd}': its positional arguments changed from {o['positional']} to {n['positional']}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--dump", type=Path)
    ap.add_argument("--old", type=Path)
    args = ap.parse_args()
    current = snapshot()
    if args.dump:
        args.dump.write_text(json.dumps(current, indent=1) + "\n", encoding="utf-8")
        return 0
    if args.update:
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(json.dumps(current, indent=1) + "\n", encoding="utf-8")
        print(f"recorded the API in {SNAPSHOT.relative_to(ROOT)}")
        return 0
    old = json.loads((args.old or SNAPSHOT).read_text(encoding="utf-8"))
    problems = breaking(old, current)
    for p in problems:
        print("BREAKING:", p)
    if not problems:
        print("no breaking changes")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
