"""Compatibility shim; canonical module lives in dotrix_backend.modules.identity.api_tokens.models."""
import sys as _sys

from dotrix_backend.modules.identity.api_tokens import models as _target

_sys.modules[__name__] = _target
