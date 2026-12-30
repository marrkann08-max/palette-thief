"""The JSON Schemas (draft 2020-12) for what Palette Thief reads and writes, shipped with the package:

- ``palette``: a palette as ``Palette.to_dict`` writes it (the ``.palette.json`` format),
- ``plan``: a transfer plan as ``save_plan`` (or ``TransferPlan.save``) writes it,
- ``settings``: processing settings, as ``PlanFile.settings`` gives them.

``path("plan")`` is the schema's file, ``load("plan")`` the schema itself.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..errors import InvalidOptionError

__all__ = ["NAMES", "load", "path"]

NAMES = ("palette", "plan", "settings")


def path(name: str) -> Path:
    """The file holding the schema called ``name`` (one of ``NAMES``)."""
    if name not in NAMES:
        raise InvalidOptionError(f"unknown schema {name!r}; choose from {', '.join(NAMES)}")
    return Path(__file__).with_name(f"{name}.schema.json")


def load(name: str) -> dict:
    """The schema called ``name`` (one of ``NAMES``), parsed."""
    return json.loads(path(name).read_text(encoding="utf-8"))
