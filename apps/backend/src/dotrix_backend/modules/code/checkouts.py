"""Compatibility shim; canonical module lives in dotrix_backend.modules.knowledge.code.checkouts."""
import sys as _sys

from dotrix_backend.modules.knowledge.code import checkouts as _target

_sys.modules[__name__] = _target
