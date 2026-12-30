"""The Python package, the npm package, its lock file and CITATION.cff must name the same release."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if not (ROOT / "tools" / "check_versions.py").exists():     # an unpacked sdist has the tests but not tools/
    pytest.skip("tools/check_versions.py is not here", allow_module_level=True)
spec = importlib.util.spec_from_file_location("check_versions", ROOT / "tools" / "check_versions.py")
check_versions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_versions)


def test_every_recorded_version_agrees():
    found = check_versions.versions()
    assert "pyproject.toml" in found and "js/package.json" in found
    assert len(set(found.values())) == 1, found


def test_a_mismatch_is_reported(tmp_path):
    (tmp_path / "js").mkdir()
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "1.0.0"\n', encoding="utf-8")
    (tmp_path / "js" / "package.json").write_text(json.dumps({"version": "1.0.1"}), encoding="utf-8")
    (tmp_path / "CITATION.cff").write_text("cff-version: 1.2.0\nversion: 1.0.0\n", encoding="utf-8")
    found = check_versions.versions(tmp_path)
    assert found == {"pyproject.toml": "1.0.0", "js/package.json": "1.0.1", "CITATION.cff": "1.0.0"}


def test_the_tag_must_match_too(capsys):
    version = check_versions.versions()["pyproject.toml"]
    assert check_versions.main(["--tag", f"v{version}"]) == 0
    assert check_versions.main(["--tag", "v99.0.0"]) == 1
