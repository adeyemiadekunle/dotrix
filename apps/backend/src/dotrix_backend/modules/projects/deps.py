"""Compatibility shim; canonical module lives in dotrix_backend.modules.workspace.projects.deps."""
import sys as _sys

from dotrix_backend.modules.workspace.projects import deps as _target

_sys.modules[__name__] = _target
