"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.workspace_runs."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import workspace_runs as _target

_sys.modules[__name__] = _target
