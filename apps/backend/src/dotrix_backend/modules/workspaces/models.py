"""Compatibility shim; canonical module lives in dotrix_backend.modules.workspace.workspaces.models."""
import sys as _sys

from dotrix_backend.modules.workspace.workspaces import models as _target

_sys.modules[__name__] = _target
