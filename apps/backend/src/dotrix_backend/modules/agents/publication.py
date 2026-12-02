"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.publication."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import publication as _target

_sys.modules[__name__] = _target
