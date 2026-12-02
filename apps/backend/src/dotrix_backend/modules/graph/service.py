"""Compatibility shim; canonical module lives in dotrix_backend.modules.knowledge.graph.service."""
import sys as _sys

from dotrix_backend.modules.knowledge.graph import service as _target

_sys.modules[__name__] = _target
