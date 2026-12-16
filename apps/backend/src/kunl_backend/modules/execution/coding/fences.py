"""Re-export of untrusted `<data>` fence helpers from `kunl_execution.fences`."""
from __future__ import annotations

from kunl_execution.fences import defuse, fence, label

__all__ = ["defuse", "fence", "label"]
