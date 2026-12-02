"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.scripts."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import scripts as _target

_sys.modules[__name__] = _target
