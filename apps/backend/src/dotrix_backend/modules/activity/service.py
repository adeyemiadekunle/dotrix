"""Compatibility shim; canonical module lives in dotrix_backend.modules.planning.activity.service."""
import sys as _sys

from dotrix_backend.modules.planning.activity import service as _target

_sys.modules[__name__] = _target
