"""Compatibility shim; canonical module lives in dotrix_backend.modules.planning.issues.router."""
import sys as _sys

from dotrix_backend.modules.planning.issues import router as _target

_sys.modules[__name__] = _target
