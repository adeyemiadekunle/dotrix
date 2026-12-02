"""Compatibility shim; canonical module lives in dotrix_backend.modules.integrations.connectors.webhook."""
import sys as _sys

from dotrix_backend.modules.integrations.connectors import webhook as _target

_sys.modules[__name__] = _target
