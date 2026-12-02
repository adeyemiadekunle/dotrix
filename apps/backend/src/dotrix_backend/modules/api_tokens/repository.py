"""Compatibility shim; canonical module lives in dotrix_backend.modules.identity.api_tokens.repository."""
import sys as _sys

from dotrix_backend.modules.identity.api_tokens import repository as _target

_sys.modules[__name__] = _target
