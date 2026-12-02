"""Compatibility shim; canonical module lives in dotrix_backend.modules.identity.invites.service."""
import sys as _sys

from dotrix_backend.modules.identity.invites import service as _target

_sys.modules[__name__] = _target
