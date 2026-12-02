"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.service."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import service as _target

_sys.modules[__name__] = _target
