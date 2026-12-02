"""Compatibility shim; canonical module lives in dotrix_backend.modules.workspace.workspaces.storage."""
import sys as _sys

from dotrix_backend.modules.workspace.workspaces import storage as _target

_sys.modules[__name__] = _target
