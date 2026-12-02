"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.checkpoints."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import checkpoints as _target

_sys.modules[__name__] = _target
