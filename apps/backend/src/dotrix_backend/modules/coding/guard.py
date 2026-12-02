"""Compatibility shim; canonical module lives in dotrix_backend.modules.execution.coding.guard."""
import sys as _sys

from dotrix_backend.modules.execution.coding import guard as _target

_sys.modules[__name__] = _target
