"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.guidance."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import guidance as _target

_sys.modules[__name__] = _target
