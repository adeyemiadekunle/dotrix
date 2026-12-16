"""Compatibility shim for `python -m dotrix_backend.worker`."""
from __future__ import annotations

import runpy

from kunl_backend.worker import *  # noqa: F403

if __name__ == "__main__":
    runpy.run_module("kunl_backend.worker", run_name="__main__")
