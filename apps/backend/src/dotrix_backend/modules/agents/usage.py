"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.usage."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import usage as _target

_sys.modules[__name__] = _target
