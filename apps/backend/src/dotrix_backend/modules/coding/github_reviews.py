"""Compatibility shim; canonical module lives in dotrix_backend.modules.execution.coding.github_reviews."""
import sys as _sys

from dotrix_backend.modules.execution.coding import github_reviews as _target

_sys.modules[__name__] = _target
