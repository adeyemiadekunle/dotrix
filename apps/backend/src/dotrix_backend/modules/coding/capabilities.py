"""Describe coding tool capabilities without granting any additional permission."""
from __future__ import annotations

from dotrix_execution.capabilities import (
    LOCAL_ANTIGRAVITY_TERMINAL,
    LOCAL_CODEX_TERMINAL,
    LOCAL_TERMINAL,
    capability_instructions,
    describe_capabilities,
    describe_skills,
)

from .tools import tool_for


def describe(run, settings) -> list[dict]:
    tool = tool_for(run.agent, run.model, settings)
    return describe_capabilities(
        agent=run.agent,
        location=run.location,
        work_mode=run.work_mode,
        browser_supported=bool(tool and tool.browser),
        coding_sandbox=settings.coding_sandbox,
    )


def skills(snapshot, capabilities):
    return describe_skills(snapshot, capabilities)


def instructions(capabilities, snapshot) -> str:
    return capability_instructions(capabilities, snapshot)


__all__ = [
    "LOCAL_ANTIGRAVITY_TERMINAL",
    "LOCAL_CODEX_TERMINAL",
    "LOCAL_TERMINAL",
    "describe",
    "instructions",
    "skills",
]
