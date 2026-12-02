"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.knowledge_tools."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import knowledge_tools as _target

_sys.modules[__name__] = _target
