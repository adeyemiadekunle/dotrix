"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.delegation."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import delegation as _target

_sys.modules[__name__] = _target
