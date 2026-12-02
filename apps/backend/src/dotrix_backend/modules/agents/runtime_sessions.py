"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.runtime_sessions."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import runtime_sessions as _target

_sys.modules[__name__] = _target
