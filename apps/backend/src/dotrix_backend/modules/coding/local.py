"""Compatibility shim; canonical module lives in dotrix_backend.modules.execution.coding.local."""
import sys as _sys

from dotrix_backend.modules.execution.coding import local as _target

_sys.modules[__name__] = _target
