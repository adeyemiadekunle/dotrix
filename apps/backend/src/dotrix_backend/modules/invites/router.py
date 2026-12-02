"""Compatibility shim; canonical module lives in dotrix_backend.modules.identity.invites.router."""
import sys as _sys

from dotrix_backend.modules.identity.invites import router as _target

_sys.modules[__name__] = _target
