"""Compatibility shim; canonical module lives in dotrix_backend.modules.integrations.connectors.import_schemas."""
import sys as _sys

from dotrix_backend.modules.integrations.connectors import import_schemas as _target

_sys.modules[__name__] = _target
