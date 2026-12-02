"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.specialist_sessions."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import specialist_sessions as _target

_sys.modules[__name__] = _target
