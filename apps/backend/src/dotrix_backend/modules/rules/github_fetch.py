"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.rules.github_fetch."""
import sys as _sys

from dotrix_backend.modules.intelligence.rules import github_fetch as _target

_sys.modules[__name__] = _target
