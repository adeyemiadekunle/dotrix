"""Compatibility shim; canonical module lives in dotrix_backend.modules.workspace.projects.readiness."""
import sys as _sys

from dotrix_backend.modules.workspace.projects import readiness as _target

_sys.modules[__name__] = _target
