"""Compatibility shim; canonical module lives in dotrix_backend.modules.workspace.projects.repo_urls."""
import sys as _sys

from dotrix_backend.modules.workspace.projects import repo_urls as _target

_sys.modules[__name__] = _target
