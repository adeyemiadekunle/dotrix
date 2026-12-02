"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.coding_outcomes."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import coding_outcomes as _target

_sys.modules[__name__] = _target
