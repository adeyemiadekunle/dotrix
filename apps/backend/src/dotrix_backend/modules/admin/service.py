"""Compatibility shim; canonical module lives in dotrix_backend.modules.operations.admin.service."""
import sys as _sys

from dotrix_backend.modules.operations.admin import service as _target

_sys.modules[__name__] = _target
