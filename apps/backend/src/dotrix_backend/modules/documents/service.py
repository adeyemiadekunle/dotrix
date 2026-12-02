"""Compatibility shim; canonical module lives in dotrix_backend.modules.knowledge.documents.service."""
import sys as _sys

from dotrix_backend.modules.knowledge.documents import service as _target

_sys.modules[__name__] = _target
