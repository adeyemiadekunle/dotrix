"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.storage_backend."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import storage_backend as _target

_sys.modules[__name__] = _target
