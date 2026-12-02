"""Compatibility shim; canonical module lives in dotrix_backend.modules.execution.coding.recovery."""
import sys as _sys

from dotrix_backend.modules.execution.coding import recovery as _target

_sys.modules[__name__] = _target
