"""Compatibility shim; canonical module lives in dotrix_backend.modules.planning.issues.render."""
import sys as _sys

from dotrix_backend.modules.planning.issues import render as _target

_sys.modules[__name__] = _target
