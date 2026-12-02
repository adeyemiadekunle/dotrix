"""Compatibility shim; canonical module lives in dotrix_backend.modules.workspace.workspaces.availability."""
import sys as _sys

from dotrix_backend.modules.workspace.workspaces import availability as _target

_sys.modules[__name__] = _target
