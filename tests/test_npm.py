"""The npm package (js/) ships js/src/palette.js and its lib/ modules; its type declarations must cover every export."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None or not (ROOT / "js").exists(),
                                reason="needs Node.js and the js/ folder of a source checkout")
sys.path.insert(0, str(ROOT / "tools"))
api_snapshot = pytest.importorskip("api_snapshot")


def _exported() -> set[str]:
    return set(re.findall(r"^export (?:async )?(?:function|const) (\w+)", api_snapshot.js_source(), re.M))


def test_public_names_are_what_the_module_exports():
    """What the tests and the API snapshot read from the source is what Node actually imports."""
    out = subprocess.run(["node", "--input-type=module", "-e",
                          "const P = await import(process.argv[1]); console.log(JSON.stringify(Object.keys(P)))",
                          (ROOT / "js" / "src" / "palette.js").as_uri()], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert set(json.loads(out.stdout)) == _exported()


def test_website_does_not_own_the_library():
    """The library imports only itself, never the website's code (docs/ holds generated copies of the library)."""
    src = ROOT / "js" / "src"
    for path in src.rglob("*.js"):
        code = re.sub(r"/\*.*?\*/|(?:^|(?<=\s))//[^\n]*", "", path.read_text(encoding="utf-8"), flags=re.S | re.M)   # comments
        for spec in re.findall(r"""(?:\bfrom|\bimport\(|new URL\()\s*["']([^"']+)["']""", code):
            assert spec.startswith("./") or spec.startswith("../") or spec.startswith("node:"), f"{path.name} imports {spec}"
            if not spec.startswith("node:"):
                assert src in (path.parent / spec).resolve().parents, f"{path.name} imports {spec}, outside js/src"


def test_types_declare_every_export():
    types = (ROOT / "js" / "palette.d.ts").read_text(encoding="utf-8")
    exported = _exported()
    declared = set(re.findall(r"^export (?:function|const) (\w+)", types, re.M))
    assert exported == declared, f"missing types: {exported - declared}; stale types: {declared - exported}"


def test_package_smoke():
    out = subprocess.run(["node", "copy.mjs"], cwd=ROOT / "js", capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    out = subprocess.run(["node", "smoke.mjs"], cwd=ROOT / "js", capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert "ok" in out.stdout


def test_javascript_matches_the_shared_fixtures():
    """js/parity.mjs checks js/src/palette.js against tests/fixtures/parity.json, the answers tests/test_fixtures.py checks here."""
    out = subprocess.run(["node", "parity.mjs"], cwd=ROOT / "js", capture_output=True, text=True)
    assert out.returncode == 0, out.stderr + out.stdout
    assert out.stdout.startswith("ok:")
