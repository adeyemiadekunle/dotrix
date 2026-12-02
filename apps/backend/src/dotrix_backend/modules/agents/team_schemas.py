"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.team_schemas."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import team_schemas as _target

_sys.modules[__name__] = _target
