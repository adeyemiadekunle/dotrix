"""Compatibility shim; canonical module lives in dotrix_backend.modules.operations.notifications.models."""
import sys as _sys

from dotrix_backend.modules.operations.notifications import models as _target

_sys.modules[__name__] = _target
