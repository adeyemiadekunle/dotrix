"""Compatibility shim; canonical module lives in dotrix_backend.modules.operations.admin.platform."""
import sys as _sys

from dotrix_backend.modules.operations.admin import platform as _target

_sys.modules[__name__] = _target
