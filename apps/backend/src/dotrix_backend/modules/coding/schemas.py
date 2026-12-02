"""Compatibility shim; canonical module lives in dotrix_backend.modules.execution.coding.schemas."""
import sys as _sys

from dotrix_backend.modules.execution.coding import schemas as _target

_sys.modules[__name__] = _target
