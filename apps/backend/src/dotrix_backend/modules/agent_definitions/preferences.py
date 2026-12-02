"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agent_definitions.preferences."""
import sys as _sys

from dotrix_backend.modules.intelligence.agent_definitions import preferences as _target

_sys.modules[__name__] = _target
