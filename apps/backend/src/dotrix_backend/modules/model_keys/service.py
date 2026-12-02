"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.model_keys.service."""
import sys as _sys

from dotrix_backend.modules.intelligence.model_keys import service as _target

_sys.modules[__name__] = _target
