"""Compatibility shim; canonical module lives in dotrix_backend.modules.knowledge.search.embeddings."""
import sys as _sys

from dotrix_backend.modules.knowledge.search import embeddings as _target

_sys.modules[__name__] = _target
