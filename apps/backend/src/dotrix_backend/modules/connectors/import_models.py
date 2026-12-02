"""Compatibility shim; canonical module lives in dotrix_backend.modules.integrations.connectors.import_models."""
import sys as _sys

from dotrix_backend.modules.integrations.connectors import import_models as _target

_sys.modules[__name__] = _target
