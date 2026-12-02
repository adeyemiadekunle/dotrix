"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.model_routing."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import model_routing as _target

_sys.modules[__name__] = _target
