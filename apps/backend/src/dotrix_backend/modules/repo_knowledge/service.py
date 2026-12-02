"""Compatibility shim; canonical module lives in dotrix_backend.modules.knowledge.repo_knowledge.service."""
import sys as _sys

from dotrix_backend.modules.knowledge.repo_knowledge import service as _target

_sys.modules[__name__] = _target
