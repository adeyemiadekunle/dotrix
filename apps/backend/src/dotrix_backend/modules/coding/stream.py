"""Compatibility shim; canonical module lives in dotrix_backend.modules.execution.coding.stream."""
import sys as _sys

from dotrix_backend.modules.execution.coding import stream as _target

_sys.modules[__name__] = _target
