"""The public API (Python, command line, JavaScript) must not change by accident: see tools/api_snapshot.py."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
api_snapshot = pytest.importorskip("api_snapshot")
pytestmark = pytest.mark.skipif(not api_snapshot.SNAPSHOT.exists(), reason="needs the source checkout's tests/api/snapshot.json")


@pytest.fixture(scope="module")
def recorded():
    return json.loads(api_snapshot.SNAPSHOT.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def current():
    return api_snapshot.snapshot()


def test_no_breaking_changes(recorded, current):
    problems = api_snapshot.breaking(recorded, current)
    assert not problems, ("Breaking API changes:\n  " + "\n  ".join(problems) + "\nIf this is intended, say so in CHANGELOG.md "
                          "(with the way to get the old behaviour back) and run: python tools/api_snapshot.py --update")


def test_snapshot_is_current(recorded, current):
    """Additions are fine, but the snapshot must record them, or a later removal would go unnoticed."""
    assert recorded == current, "the API changed (without breaking anything): run python tools/api_snapshot.py --update"


def test_the_checker_catches_breaks(recorded):
    """Each kind of break, made on a copy of the snapshot, is reported."""
    import copy

    def broken(edit):
        new = copy.deepcopy(recorded)
        edit(new)
        return api_snapshot.breaking(recorded, new)

    assert broken(lambda a: a["python"].pop("palette"))
    assert broken(lambda a: a["python"]["transfer"]["params"].pop(1))
    assert broken(lambda a: a["python"]["transfer"]["params"][2].update(default={"value": "99"}))
    assert broken(lambda a: a["python"]["transfer"]["params"].append({"name": "new", "kind": "POSITIONAL_OR_KEYWORD", "default": None}))
    assert broken(lambda a: a["cli"]["extract"]["options"].pop())
    assert broken(lambda a: a["javascript"].pop("transfer"))
    assert not broken(lambda a: a["python"]["transfer"]["params"].append(
        {"name": "extra", "kind": "KEYWORD_ONLY", "default": {"value": "None"}}))
