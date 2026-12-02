"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.skill_snapshots."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import skill_snapshots as _target

_sys.modules[__name__] = _target
