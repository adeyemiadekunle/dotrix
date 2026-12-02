"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.fx_pilot."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import fx_pilot as _target

_sys.modules[__name__] = _target
