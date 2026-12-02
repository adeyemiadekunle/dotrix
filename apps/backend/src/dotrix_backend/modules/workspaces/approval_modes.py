"""Compatibility shim; canonical module lives in dotrix_backend.modules.workspace.workspaces.approval_modes."""
import sys as _sys

from dotrix_backend.modules.workspace.workspaces import approval_modes as _target

_sys.modules[__name__] = _target
