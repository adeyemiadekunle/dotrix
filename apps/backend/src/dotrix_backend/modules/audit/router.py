"""Compatibility shim; canonical module lives in dotrix_backend.modules.governance.audit.router."""
import sys as _sys

from dotrix_backend.modules.governance.audit import router as _target

_sys.modules[__name__] = _target
