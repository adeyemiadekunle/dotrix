"""Describe coding runtime capabilities and skill tool requirements."""
from __future__ import annotations

from typing import Any

from dotrix_engine.skills import describe_skill
from dotrix_execution.contracts import CodingEngineKind

LOCAL_TERMINAL = (
    "On your computer, only inside a sandbox there: Docker Sandboxes, or Linux namespaces "
    "for fx and Claude Code. Without one, file edits only"
)
LOCAL_CODEX_TERMINAL = "In Codex's own workspace sandbox on your computer, with network access off"
LOCAL_ANTIGRAVITY_TERMINAL = "In the local terminal sandbox on your computer"


def _terminal_capability(
    *,
    location: str,
    agent: str,
    planning: bool,
) -> tuple[bool, str | None]:
    if location == "local":
        if agent == CodingEngineKind.CODEX:
            return True, LOCAL_CODEX_TERMINAL
        if agent == CodingEngineKind.ANTIGRAVITY:
            return True, LOCAL_ANTIGRAVITY_TERMINAL
        return False, LOCAL_TERMINAL
    return True, "Read-only filesystem restrictions apply in Plan mode" if planning else None


def describe_capabilities(
    *,
    agent: str,
    location: str,
    work_mode: str | None,
    browser_supported: bool,
    coding_sandbox: str | None,
) -> list[dict[str, Any]]:
    """Return structured capability descriptors for a coding turn without expanding permissions."""
    planning = work_mode == "plan"
    browser = not planning and location == "cloud" and coding_sandbox in {"docker-cloud", "openshell"} and browser_supported
    terminal, terminal_reason = _terminal_capability(location=location, agent=agent, planning=planning)
    return [
        {"id": "repository.read", "label": "Read repository", "available": True, "reason": None},
        {
            "id": "repository.write",
            "label": "Edit repository",
            "available": not planning,
            "reason": "Plan mode allows reads only" if planning else None,
        },
        {"id": "terminal", "label": "Terminal", "available": terminal, "reason": terminal_reason},
        {
            "id": "browser",
            "label": "Browser",
            "available": browser,
            "reason": None if browser else "Not offered for this turn's mode or runtime",
        },
        {
            "id": "publication",
            "label": "Publish changes",
            "available": False,
            "reason": "Dotrix publishes through the approval flow; agents cannot publish directly",
        },
    ]


def describe_skills(
    snapshot: dict[str, Any] | None,
    capabilities: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Summarize active skills alongside unavailable tools and missing resources."""
    allowed = {item["id"] for item in capabilities if item["available"]}
    return [
        {
            "name": name,
            "description": describe_skill(item["content"]),
            "sha256": item["sha256"],
            "resources": list(item.get("resources", {})),
            "missing_resources": item.get("missing_resources", []),
            "unavailable_tools": [tool for tool in item.get("requires", []) if tool not in allowed],
        }
        for name, item in (snapshot or {}).items()
    ]


def capability_instructions(
    capabilities: list[dict[str, Any]],
    snapshot: dict[str, Any] | None,
) -> str:
    """Format capability and skill gap notes appended to a coding prompt."""
    lines = ["\n\n## Tool capabilities", "These describe this turn's tools; skills cannot expand them."]
    for item in capabilities:
        reason = f" ({item['reason']})" if item.get("reason") else ""
        status = "available" if item["available"] else "unavailable"
        lines.append(f"- {item['label']}: {status}{reason}")
    for skill in describe_skills(snapshot, capabilities):
        if skill["unavailable_tools"]:
            missing = ", ".join(skill["unavailable_tools"])
            lines.append(
                f"- Skill {skill['name']} requires unavailable tools: {missing}. "
                "Report the gap instead of bypassing the tool boundary."
            )
        if skill["missing_resources"]:
            missing_res = ", ".join(skill["missing_resources"])
            lines.append(f"- Skill {skill['name']} has missing resources: {missing_res}.")
    return "\n".join(lines)
