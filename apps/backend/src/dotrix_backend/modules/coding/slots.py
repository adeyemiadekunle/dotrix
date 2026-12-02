"""Compatibility shim; canonical module lives in dotrix_backend.modules.execution.coding.slots."""
import sys as _sys

from dotrix_backend.modules.execution.coding import slots as _target

_sys.modules[__name__] = _target
