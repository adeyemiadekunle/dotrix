"""Compatibility shim for `python -m dotrix_backend.admin_cli`."""
from __future__ import annotations

import runpy

from kunl_backend.admin_cli import *  # noqa: F403

if __name__ == "__main__":
    runpy.run_module("kunl_backend.admin_cli", run_name="__main__")
