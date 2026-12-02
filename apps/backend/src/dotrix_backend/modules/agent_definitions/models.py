"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agent_definitions.models."""
import sys as _sys

from dotrix_backend.modules.intelligence.agent_definitions import models as _target

_sys.modules[__name__] = _target
