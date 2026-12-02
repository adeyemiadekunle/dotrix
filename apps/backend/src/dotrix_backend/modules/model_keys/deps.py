"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.model_keys.deps."""
import sys as _sys

from dotrix_backend.modules.intelligence.model_keys import deps as _target

_sys.modules[__name__] = _target
