"""Check that every place the release version is written agrees.

    python tools/check_versions.py          # prints the version, exits 1 if any differ
    python tools/check_versions.py --tag v0.2.0   # and that the tag names it too

Read: pyproject.toml ([project] version), js/package.json, js/package-lock.json (top level and its root
package entry) and CITATION.cff (``version:``), when that file exists.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _pyproject(root: Path) -> str:
    text = (root / "pyproject.toml").read_text(encoding="utf-8")
    try:
        import tomllib
    except ModuleNotFoundError:     # Python 3.10: the [project] table's version line is enough
        section = re.search(r"^\[project\]\s*$(.*?)(?=^\[|\Z)", text, re.M | re.S)
        found = re.search(r'^version\s*=\s*"([^"]+)"', section.group(1) if section else "", re.M)
        if not found:
            raise SystemExit("pyproject.toml: no [project] version") from None
        return found.group(1)
    return tomllib.loads(text)["project"]["version"]


def versions(root: Path = ROOT) -> dict[str, str]:
    """Every recorded version, by where it was found."""
    found = {"pyproject.toml": _pyproject(root)}
    package = root / "js" / "package.json"
    if package.exists():
        found["js/package.json"] = json.loads(package.read_text(encoding="utf-8"))["version"]
    lock = root / "js" / "package-lock.json"
    if lock.exists():
        data = json.loads(lock.read_text(encoding="utf-8"))
        found["js/package-lock.json"] = data["version"]
        if "" in data.get("packages", {}):
            found['js/package-lock.json packages[""]'] = data["packages"][""]["version"]
    citation = root / "CITATION.cff"
    if citation.exists():
        m = re.search(r"^version:\s*[\"']?([^\"'\s]+)", citation.read_text(encoding="utf-8"), re.M)
        found["CITATION.cff"] = m.group(1) if m else "(missing)"
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tag", help="a release tag such as v0.2.0 that must name the same version")
    args = ap.parse_args(argv)
    found = versions()
    if args.tag:
        found["tag"] = args.tag.removeprefix("v")
    if len(set(found.values())) != 1:
        for where, v in found.items():
            print(f"  {where}: {v}", file=sys.stderr)
        print("versions differ", file=sys.stderr)
        return 1
    print(next(iter(found.values())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
