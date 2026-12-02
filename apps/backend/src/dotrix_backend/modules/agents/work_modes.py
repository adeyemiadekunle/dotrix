"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.work_modes."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import work_modes as _target

_sys.modules[__name__] = _target
