"""Compatibility shim; canonical module lives in dotrix_backend.modules.automation.automations.service."""
import sys as _sys

from dotrix_backend.modules.automation.automations import service as _target

_sys.modules[__name__] = _target
