"""Admission policy shared by Nova handoffs and the coding service."""
from __future__ import annotations

from dotrix_backend.core.settings import Settings

NOVA_KAI_PAUSED = "Nova-to-Kai handoffs are temporarily paused. You can start Kai directly from Code."


def handoff_paused(settings: Settings | None) -> bool:
    return settings is not None and not settings.nova_kai_handoffs_enabled
