"""Compatibility shim; canonical module lives in dotrix_backend.modules.automation.automations.models."""
import sys as _sys

from dotrix_backend.modules.automation.automations import models as _target

_sys.modules[__name__] = _target
