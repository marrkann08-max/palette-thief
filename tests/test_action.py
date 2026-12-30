"""The repository's GitHub Action (action.yml): inputs reach the shell only as quoted environment variables.

GitHub expands ``${{ ... }}`` into a ``run:`` script before the shell sees it, so an input written there becomes shell
code: a path with a space splits in two, and one containing ``$(...)`` runs. The action instead passes every input
through ``env:`` and expands it in double quotes. These tests check that statically, then run the action's script
with bash (where there is one) on paths with spaces, quotes and a leading dash, without GitHub.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
ACTION = ROOT / "action.yml"
WORKFLOW = ROOT / ".github" / "workflows" / "action-test.yml"
if not ACTION.exists():   # the tests run against an installed wheel or sdist, away from the repository
    pytest.skip("needs the repository's action.yml", allow_module_level=True)


def _run_blocks(text: str) -> list[str]:
    """The script of every ``run:`` step (block scalars and one-line ``run: ...``)."""
    lines = text.splitlines()
    blocks = []
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*)(?:- )?run:\s*(.*)$", line)
        if not m:
            continue
        indent, rest = len(m.group(1)), m.group(2)
        if rest and rest[0] not in "|>":
            blocks.append(rest)
            continue
        body = []
        for following in lines[i + 1:]:
            if following.strip() and len(following) - len(following.lstrip()) <= indent:
                break
            body.append(following)
        blocks.append("\n".join(body))
    return blocks


def test_no_expression_is_expanded_inside_the_actions_scripts():
    blocks = _run_blocks(ACTION.read_text(encoding="utf-8"))
    assert len(blocks) >= 2
    for block in blocks:
        assert "${{" not in block, f"an expression inside a run: script (pass it through env: instead):\n{block}"


def test_no_input_is_expanded_inside_the_action_workflows_scripts():
    for block in _run_blocks(WORKFLOW.read_text(encoding="utf-8")):
        for expr in re.findall(r"\$\{\{(.*?)\}\}", block):
            assert not re.search(r"\b(inputs|github\.head_ref)\b|\.outputs\.file\b", expr), f"${{{{{expr}}}}} in a run: script"


def test_every_input_reaches_the_script_through_env():
    text = ACTION.read_text(encoding="utf-8")
    inputs = re.findall(r"^  (\w+):\n    description:", text.split("outputs:")[0], re.M)
    assert {"image", "colours", "output", "format", "name", "vivid", "together"} <= set(inputs)
    for name in inputs:
        assert re.search(r"^\s+[A-Z_]+: \$\{\{ inputs\." + name + r" \}\}$", text, re.M), f"input {name!r} is not passed through env:"


def test_the_workflow_tries_a_path_with_spaces():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert re.search(r"image: .*\S \S.*\.png", text) or "image: |" in text


def _script() -> str:
    text = ACTION.read_text(encoding="utf-8")
    step = text[text.index("id: extract"):]
    return _run_blocks(step)[0]


def _bash() -> str | None:
    bash = shutil.which("bash")
    if bash is None or "system32" in bash.lower():   # Windows' bash.exe starts WSL, not a shell for this machine
        return None
    try:
        subprocess.run([bash, "-c", "true"], check=True, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return bash


@pytest.fixture
def action(tmp_path):
    """Run the action's script as GitHub would (inputs in the environment), with palette-thief from this checkout."""
    bash = _bash()
    if bash is None:
        pytest.skip("needs bash")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    shim = bin_dir / "palette-thief"
    shim.write_text(f'#!/usr/bin/env bash\nexec "{Path(sys.executable).as_posix()}" -m palette_thief "$@"\n', newline="\n")
    shim.chmod(0o755)
    work = tmp_path / "work dir"
    work.mkdir()

    def run(**inputs):
        env = {**os.environ, "COLOURS": "3", "OUTPUT": "palette.css", "FORMAT": "", "NAME": "brand", "VIVID": "0",
               "TOGETHER": "false", "GITHUB_OUTPUT": str(tmp_path / "github_output"),
               "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"), **inputs}
        env["PATH"] = str(bin_dir) + os.pathsep + env["PATH"]
        src = str(ROOT / "src")
        env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "") if env.get("PYTHONPATH") else src
        for f in ("github_output", "summary"):
            (tmp_path / f).write_text("")
        result = subprocess.run([bash, "-c", _script()], cwd=work, env=env, capture_output=True, text=True, timeout=300)
        outputs = dict(line.split("=", 1) for line in (tmp_path / "github_output").read_text().splitlines() if "=" in line)
        return result, outputs

    return work, run


def _picture(path: Path, colour) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = np.zeros((16, 16, 3), np.uint8)
    img[:8] = colour
    img[8:] = (250, 250, 250)
    Image.fromarray(img).save(path)
    return path


def test_one_path_with_spaces(action):
    work, run = action
    _picture(work / "my pictures" / "sun set.png", (200, 40, 20))
    (work / "out put").mkdir()
    result, outputs = run(IMAGES="my pictures/sun set.png", OUTPUT="out put/brand colours.css")
    assert result.returncode == 0, result.stderr
    assert (work / "out put" / "brand colours.css").read_text().startswith(":root")
    assert outputs["file"] == "out put/brand colours.css"
    assert re.fullmatch(r"(#[0-9a-f]{6} ?)+", outputs["colours"])


def test_several_paths_one_per_line(action):
    work, run = action
    _picture(work / "a b" / "first one.png", (200, 40, 20))
    _picture(work / "a b" / "-second 'quoted' $(touch pwned).png", (20, 40, 200))
    result, outputs = run(IMAGES="  a b/first one.png\n\na b/-second 'quoted' $(touch pwned).png\n", TOGETHER="true", FORMAT="hex",
                          OUTPUT="all.hex")
    assert result.returncode == 0, result.stderr
    assert not (work / "pwned").exists()
    assert len((work / "all.hex").read_text().split()) >= 2


def test_paths_separated_by_spaces_still_work(action):
    work, run = action
    _picture(work / "one.png", (200, 40, 20))
    _picture(work / "two.png", (20, 40, 200))
    result, _ = run(IMAGES="one.png two.png", TOGETHER="true")
    assert result.returncode == 0, result.stderr
    assert (work / "palette.css").exists()


def test_hostile_text_is_never_run(action):
    work, run = action
    result, _ = run(IMAGES="$(touch pwned1); touch pwned2", NAME='x"; touch pwned3; "', OUTPUT="`touch pwned4`.css")
    assert result.returncode != 0   # no such pictures
    assert not [p.name for p in work.iterdir() if p.name.startswith("pwned")]


def test_an_empty_image_input_is_an_error(action):
    _, run = action
    result, _ = run(IMAGES="\n \n")
    assert result.returncode != 0
    assert "image input is empty" in result.stdout
