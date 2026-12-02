"""Compatibility shim; canonical module lives in dotrix_backend.modules.identity.auth.schemas."""
import sys as _sys

from dotrix_backend.modules.identity.auth import schemas as _target

_sys.modules[__name__] = _target
