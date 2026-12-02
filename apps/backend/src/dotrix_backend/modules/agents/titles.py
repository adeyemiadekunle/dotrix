"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.titles."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import titles as _target

_sys.modules[__name__] = _target
