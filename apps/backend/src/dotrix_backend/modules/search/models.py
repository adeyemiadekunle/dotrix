"""Compatibility shim; canonical module lives in dotrix_backend.modules.knowledge.search.models."""
import sys as _sys

from dotrix_backend.modules.knowledge.search import models as _target

_sys.modules[__name__] = _target
