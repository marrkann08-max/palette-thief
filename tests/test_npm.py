"""The npm package (js/) ships js/src/palette.js; its type declarations must cover every export."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None or not (ROOT / "js").exists(),
                                reason="needs Node.js and the js/ folder of a source checkout")


def test_types_declare_every_export():
    code = (ROOT / "js" / "src" / "palette.js").read_text(encoding="utf-8")
    types = (ROOT / "js" / "palette.d.ts").read_text(encoding="utf-8")
    exported = set(re.findall(r"^export (?:async )?(?:function|const) (\w+)", code, re.M))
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
