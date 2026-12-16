"""Compatibility shim for `python -m dotrix_backend.serve`."""
from __future__ import annotations

import runpy

from kunl_backend.serve import main, source_dirs

__all__ = ["main", "source_dirs"]

if __name__ == "__main__":
    runpy.run_module("kunl_backend.serve", run_name="__main__")
