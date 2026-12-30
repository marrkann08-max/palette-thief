"""The promise-based worker API (js/src/palette-async.js): its types, and its Node tests (js/test/async.test.mjs)."""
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


def _arity() -> dict[str, int]:
    code = (ROOT / "js" / "src" / "palette-async.js").read_text(encoding="utf-8")
    block = re.search(r"export const ARITY = Object\.freeze\(\{(.*?)\}\);", code, re.S)
    assert block
    return {name: int(n) for name, n in re.findall(r"(\w+): (\d+)", block.group(1))}


def test_every_method_is_a_palette_js_function_with_types():
    palette_js = api_snapshot.js_source()   # palette.js and the lib/ modules it re-exports from
    exported = set(re.findall(r"^export (?:async )?(?:function|const) (\w+)", palette_js, re.M))
    types = (ROOT / "js" / "palette-async.d.ts").read_text(encoding="utf-8")
    declared = set(re.findall(r"^  (\w+): Async<typeof P\.(\w+)>;", types, re.M))
    arity = _arity()
    assert set(arity) <= exported, f"not functions of palette.js: {set(arity) - exported}"
    assert {(n, n) for n in arity} == declared, "palette-async.d.ts must declare exactly the methods in ARITY"


def test_arity_matches_the_functions_parameters():
    """The controls object comes after the function's own parameters, so ARITY must count them all."""
    palette_js = api_snapshot.js_source()   # palette.js and the lib/ modules it re-exports from
    for name, n in _arity().items():
        m = re.search(rf"^export function {name}\(([^)]*)\)|^export const {name} = \(([^)]*)\) =>", palette_js, re.M)
        assert m, name
        params = (m.group(1) if m.group(1) is not None else m.group(2)) or ""
        depth, count, cur = 0, 0, ""
        for ch in params + ",":
            depth += ch in "{[(" and 1 or 0
            depth -= ch in "}])" and 1 or 0
            if ch == "," and depth == 0:
                count += bool(cur.strip())
                cur = ""
            else:
                cur += ch
        assert count == n, f"{name} takes {count} parameters, ARITY says {n}"


def test_async_api_in_node():
    out = subprocess.run(["node", "copy.mjs"], cwd=ROOT / "js", capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    out = subprocess.run(["node", "--test", "test/async.test.mjs"], cwd=ROOT / "js", capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stdout + out.stderr
