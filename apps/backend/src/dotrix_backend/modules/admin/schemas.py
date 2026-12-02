"""Compatibility shim; canonical module lives in dotrix_backend.modules.operations.admin.schemas."""
import sys as _sys

from dotrix_backend.modules.operations.admin import schemas as _target

_sys.modules[__name__] = _target
