"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.llm."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import llm as _target

_sys.modules[__name__] = _target
