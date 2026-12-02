"""Compatibility shim; canonical module lives in dotrix_backend.modules.planning.issues.schemas."""
import sys as _sys

from dotrix_backend.modules.planning.issues import schemas as _target

_sys.modules[__name__] = _target
