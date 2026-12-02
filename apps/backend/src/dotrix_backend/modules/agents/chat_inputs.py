"""Compatibility shim; canonical module lives in dotrix_backend.modules.intelligence.agents.chat_inputs."""
import sys as _sys

from dotrix_backend.modules.intelligence.agents import chat_inputs as _target

_sys.modules[__name__] = _target
