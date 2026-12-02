"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agent_definitions.service."""
import sys as _sys

from dotrix_backend.modules.intelligence.agent_definitions import service as _target

_sys.modules[__name__] = _target
