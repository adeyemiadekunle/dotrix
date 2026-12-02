"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.unattended."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import unattended as _target

_sys.modules[__name__] = _target
