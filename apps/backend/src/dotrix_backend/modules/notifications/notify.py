"""Compatibility shim; canonical module lives in dotrix_backend.modules.operations.notifications.notify."""
import sys as _sys

from dotrix_backend.modules.operations.notifications import notify as _target

_sys.modules[__name__] = _target
