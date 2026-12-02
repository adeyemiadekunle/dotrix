"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agent_definitions.router."""
import sys as _sys

from dotrix_backend.modules.intelligence.agent_definitions import router as _target

_sys.modules[__name__] = _target
