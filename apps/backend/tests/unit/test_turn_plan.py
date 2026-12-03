"""Unit tests for live turn plan events across cloud and local coding parsers."""
from __future__ import annotations

import json
from pathlib import Path

from dotrix_backend.modules.execution.coding.tools import (
    OPENCODE_PROVIDERS,
    Antigravity,
    ClaudeCode,
    Codex,
    Fx,
    OpenCode,
    Usage,
)
from dotrix_cli.runner import Outcome, parse_line


def test_cloud_drivers_emit_normalized_plan_steps() -> None:
    provider = OPENCODE_PROVIDERS["openai"]
    # fx ACP plan event
    fx_parsed = Fx(provider).parse(
        json.dumps({"type": "plan", "entries": [
            {"content": "Inspect API", "status": "completed"},
            {"content": "Add tests", "status": "in_progress"},
        ]}),
        Usage(),
    )
    assert len(fx_parsed.steps) == 1
    assert fx_parsed.steps[0].kind == "plan"
    assert json.loads(fx_parsed.steps[0].text) == [
        {"title": "Inspect API", "status": "completed"},
        {"title": "Add tests", "status": "in_progress"},
    ]

    # Claude Code TodoWrite tool_use
    claude_parsed = ClaudeCode().parse(
        json.dumps({
            "type": "assistant",
            "message": {"content": [{
                "type": "tool_use",
                "id": "tu-1",
                "name": "TodoWrite",
                "input": {"todos": [{"content": "Fix bug", "status": "pending"}]},
            }]},
        }),
        Usage(),
    )
    assert len(claude_parsed.steps) == 1
    assert claude_parsed.steps[0].kind == "plan"
    assert json.loads(claude_parsed.steps[0].text) == [{"title": "Fix bug", "status": "pending"}]

    # Codex todo_list item
    codex_parsed = Codex().parse(
        json.dumps({
            "type": "item.updated",
            "item": {"type": "todo_list", "items": [
                {"text": "Read file", "completed": True},
                {"text": "Write test", "completed": False},
            ]},
        }),
        Usage(),
    )
    assert len(codex_parsed.steps) == 1
    assert codex_parsed.steps[0].kind == "plan"
    assert json.loads(codex_parsed.steps[0].text) == [
        {"title": "Read file", "status": "completed"},
        {"title": "Write test", "status": "pending"},
    ]

    # OpenCode todowrite tool_use
    oc_parsed = OpenCode(provider).parse(
        json.dumps({
            "type": "tool_use",
            "part": {"tool": "todowrite", "state": {"input": {"todos": [{"content": "Ship it", "status": "done"}]}}},
        }),
        Usage(),
    )
    assert len(oc_parsed.steps) == 1
    assert oc_parsed.steps[0].kind == "plan"
    assert json.loads(oc_parsed.steps[0].text) == [{"title": "Ship it", "status": "completed"}]

    # Antigravity update_steps tool_info
    agy_parsed = Antigravity().parse(
        json.dumps({
            "event": "step_update",
            "step_update": {
                "step_index": 3,
                "tool_info": {
                    "id": "agy-1",
                    "name": "update_steps",
                    "parameters": {"steps": [
                        {"title": "Check config", "status": "done"},
                        {"title": "Write fix", "status": "in_progress"},
                    ]},
                },
            },
        }),
        Usage(),
    )
    assert len(agy_parsed.steps) == 1
    assert agy_parsed.steps[0].kind == "plan"
    assert json.loads(agy_parsed.steps[0].text) == [
        {"title": "Check config", "status": "completed"},
        {"title": "Write fix", "status": "in_progress"},
    ]


def test_local_runner_emits_plan_events(tmp_path: Path) -> None:
    out = Outcome(root=tmp_path)
    parse_line(json.dumps({"type": "plan", "entries": [{"content": "Local step", "status": "in_progress"}]}), out)
    assert out.events[-1]["kind"] == "plan"
    assert json.loads(out.events[-1]["text"]) == [{"title": "Local step", "status": "in_progress"}]

    parse_line(
        json.dumps({
            "event": "step_update",
            "step_update": {
                "step_index": 5,
                "tool_info": {
                    "id": "agy-local-1",
                    "name": "update_steps",
                    "parameters": {"steps": [{"title": "Verify locally", "status": "pending"}]},
                },
            },
        }),
        out,
    )
    assert out.events[-1]["kind"] == "plan"
    assert json.loads(out.events[-1]["text"]) == [{"title": "Verify locally", "status": "pending"}]


def test_add_events_preserves_latest_plan_beyond_rolling_window() -> None:
    import uuid
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from dotrix_backend.modules.execution.coding.runner import MAX_EVENTS, add_events

    now = datetime.now(UTC).isoformat()
    run = SimpleNamespace(
        workspace_id=uuid.uuid4(),
        id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        event_count=0,
        events=[],
    )
    recorded = []
    session = SimpleNamespace(add=recorded.append)
    plan_event = {"at": now, "kind": "plan", "text": json.dumps([{"title": "Persist me", "status": "in_progress"}]), "ref": "turn-plan"}
    add_events(run, session, events=[plan_event])  # type: ignore[arg-type]
    filler = [{"at": now, "kind": "tool", "text": f"Read file_{i}.py"} for i in range(MAX_EVENTS + 25)]
    add_events(run, session, events=filler)  # type: ignore[arg-type]

    assert len(run.events) == MAX_EVENTS
    assert run.events[0]["kind"] == "plan"
    assert json.loads(run.events[0]["text"]) == [{"title": "Persist me", "status": "in_progress"}]
