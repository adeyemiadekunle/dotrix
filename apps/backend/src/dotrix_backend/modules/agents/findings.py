"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.findings."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import findings as _target

_sys.modules[__name__] = _target
