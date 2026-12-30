"""Randomised differential testing of the Python package against the JavaScript port, on both of its paths (plain
JavaScript and WebAssembly): tools/diff_test.py and js/test/differential.mjs, whose docstring lists the tolerances
and the known, documented differences. 50 cases by default; PALETTE_THIEF_DIFF_N=1000 for a thorough run
(PALETTE_THIEF_DIFF_SEED picks other random cases)."""
import copy
import importlib.util
import os
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if shutil.which("node") is None or not (ROOT / "js").exists() or not (ROOT / "tools" / "diff_test.py").exists():
    pytest.skip("needs Node.js, and the js/ and tools/ folders of a source checkout", allow_module_level=True)

_spec = importlib.util.spec_from_file_location("diff_test", ROOT / "tools" / "diff_test.py")
diff_test = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(diff_test)

N = int(os.environ.get("PALETTE_THIEF_DIFF_N", "50"))
SEED = int(os.environ.get("PALETTE_THIEF_DIFF_SEED", "20261229"))
KNOWN = {"round-half", "oklch-white", "json-escaping"}


def test_python_and_javascript_agree_on_random_cases():
    report = diff_test.run(N, SEED)
    assert report["checks"] >= 5 * N
    assert not report["failures"], "\n".join(map(str, report["failures"][:20]))
    assert {k["class"] for k in report["known"]} <= KNOWN


def test_every_kind_is_covered():
    kinds = {c["kind"] for c in diff_test.make_cases(len(diff_test.KINDS))}
    assert kinds == set(diff_test.KINDS)
    cases = diff_test.make_cases(200, 1)
    assert {c["options"]["match"] for c in cases if c["kind"] == "transfer"} == set(diff_test.JS_MATCHES)
    assert any(len(c["image"][0][0]) == 4 for c in cases if c["kind"] in ("palette", "transfer"))
    assert {c["mode"] for c in cases if c["kind"] == "palette"} == {"few", "clustered"}


def _nudge(x, by):
    if isinstance(x, list):
        return [_nudge(v, by) for v in x]
    if isinstance(x, str):
        return x + " "
    return x + by if isinstance(x, float) else x


def test_the_harness_catches_a_wrong_answer():
    """Every kind of case fails when Python's recorded answer is off: the comparison is not vacuous."""
    cases = diff_test.make_cases(2 * len(diff_test.KINDS), 3)
    broken = []
    for c in cases:
        c = copy.deepcopy(c)
        c["known"] = []
        c["py"] = {k: _nudge(v, 0.25) for k, v in c["py"].items()}
        broken.append(c)
    report = diff_test.check_in_node(broken)
    assert {f["id"] for f in report["failures"]} == {c["id"] for c in broken}


@pytest.mark.xfail(strict=True, reason="BUG: export(..., 'json'/'tailwind') text differs between the ports for a non-ASCII "
                                       "palette name: Python escapes it (json.dumps ensure_ascii), JavaScript does not; "
                                       "palette.js promises the same text as export.py")
@pytest.mark.parametrize("fmt", ["json", "tailwind"])
def test_json_exports_of_non_ascii_names_are_the_same_text(fmt):
    from palette_thief import export

    case = {"id": 0, "kind": "export", "colours": [[0.5, 0.2, 0.1]], "shares": [1.0], "name": "caf\u00e9",
            "py": {fmt: export([[0.5, 0.2, 0.1]], [1.0], fmt, name="caf\u00e9")}}
    report = diff_test.check_in_node([case])
    assert not report["failures"] and not report["known"], report
