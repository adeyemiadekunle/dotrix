"""Compatibility shim; canonical module lives in dotrix_backend.modules.workspace.workspaces.permissions."""
import sys as _sys

from dotrix_backend.modules.workspace.workspaces import permissions as _target

_sys.modules[__name__] = _target
