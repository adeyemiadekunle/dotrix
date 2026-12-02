"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.rules.router."""
import sys as _sys

from dotrix_backend.modules.intelligence.rules import router as _target

_sys.modules[__name__] = _target
