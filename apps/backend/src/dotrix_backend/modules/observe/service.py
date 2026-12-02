"""Compatibility shim; canonical module lives in dotrix_backend.modules.operations.observe.service."""
import sys as _sys

from dotrix_backend.modules.operations.observe import service as _target

_sys.modules[__name__] = _target
