"""Compatibility shim; canonical module lives in dotrix_backend.modules.identity.web.session."""
import sys as _sys

from dotrix_backend.modules.identity.web import session as _target

_sys.modules[__name__] = _target
