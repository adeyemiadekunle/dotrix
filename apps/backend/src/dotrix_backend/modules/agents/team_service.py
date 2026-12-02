"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.team_service."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import team_service as _target

_sys.modules[__name__] = _target
