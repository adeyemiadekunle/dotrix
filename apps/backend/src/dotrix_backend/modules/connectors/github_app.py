"""Compatibility shim; canonical module lives in dotrix_backend.modules.integrations.connectors.github_app."""
import sys as _sys

from dotrix_backend.modules.integrations.connectors import github_app as _target

_sys.modules[__name__] = _target
