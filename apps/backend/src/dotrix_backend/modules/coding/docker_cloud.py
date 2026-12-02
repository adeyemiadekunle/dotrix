"""Compatibility shim; canonical module lives in dotrix_backend.modules.execution.coding.docker_cloud."""
import sys as _sys

from dotrix_backend.modules.execution.coding import docker_cloud as _target

_sys.modules[__name__] = _target
