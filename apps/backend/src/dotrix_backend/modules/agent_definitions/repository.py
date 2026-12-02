"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agent_definitions.repository."""
import sys as _sys

from dotrix_backend.modules.intelligence.agent_definitions import repository as _target

_sys.modules[__name__] = _target
