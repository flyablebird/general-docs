#!/usr/bin/env python3
"""Repository entry point for the bundled General Docs CLI."""

from __future__ import annotations

import runpy
from pathlib import Path


if __name__ == "__main__":
    runpy.run_path(
        str(Path(__file__).resolve().parents[1] / ".docctl" / "docctl.py"),
        run_name="__main__",
    )
