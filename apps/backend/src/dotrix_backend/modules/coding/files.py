"""Compatibility shim; canonical module lives in dotrix_backend.modules.execution.coding.files."""
import sys as _sys

from dotrix_backend.modules.execution.coding import files as _target

_sys.modules[__name__] = _target
