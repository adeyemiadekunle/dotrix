"""Compatibility shim; canonical module lives in dotrix_backend.modules.operations.admin.growth."""
import sys as _sys

from dotrix_backend.modules.operations.admin import growth as _target

_sys.modules[__name__] = _target
