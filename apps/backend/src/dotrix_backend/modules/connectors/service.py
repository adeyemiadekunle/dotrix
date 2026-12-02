"""Compatibility shim; canonical module lives in dotrix_backend.modules.integrations.connectors.service."""
import sys as _sys

from dotrix_backend.modules.integrations.connectors import service as _target

_sys.modules[__name__] = _target
