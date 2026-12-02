"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.research.models."""
import sys as _sys

from dotrix_backend.modules.intelligence.research import models as _target

_sys.modules[__name__] = _target
