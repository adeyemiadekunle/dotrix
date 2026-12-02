"""Compatibility shim; canonical module lives in dotrix_backend.modules.execution.coding.research."""
import sys as _sys

from dotrix_backend.modules.execution.coding import research as _target

_sys.modules[__name__] = _target
