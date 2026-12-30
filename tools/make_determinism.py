"""Rewrite tests/fixtures/compat/determinism.json: the answers tests/test_determinism.py compares across platforms.

    python tools/make_determinism.py

Only after an intended change in results (and say so in the commit): the file is how CI on other systems learns what
this machine computed.
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

if __name__ == "__main__":
    spec = importlib.util.spec_from_file_location("test_determinism", ROOT / "tests" / "test_determinism.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.write()
    print(f"wrote {module.FILE.relative_to(ROOT)} ({module.FILE.stat().st_size // 1024} KiB)")
