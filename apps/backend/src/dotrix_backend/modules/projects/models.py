"""Compatibility shim; canonical module lives in dotrix_backend.modules.workspace.projects.models."""
import sys as _sys

from dotrix_backend.modules.workspace.projects import models as _target

_sys.modules[__name__] = _target
