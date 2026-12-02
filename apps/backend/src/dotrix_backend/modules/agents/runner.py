"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.runner."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import runner as _target

_sys.modules[__name__] = _target
