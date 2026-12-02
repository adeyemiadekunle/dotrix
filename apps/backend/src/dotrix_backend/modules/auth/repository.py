"""Compatibility shim; canonical module lives in dotrix_backend.modules.identity.auth.repository."""
import sys as _sys

from dotrix_backend.modules.identity.auth import repository as _target

_sys.modules[__name__] = _target
