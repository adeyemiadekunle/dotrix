"""Unit tests for live turn plan events across cloud and local coding parsers."""
from __future__ import annotations

import json
from pathlib import Path

from dotrix_backend.modules.execution.coding.tools import (
    FX_PROVIDERS,
    Fx,
    Usage,
)
from dotrix_cli.runner import Outcome, parse_line


def test_cloud_drivers_emit_normalized_plan_steps() -> None:
    provider = FX_PROVIDERS["openai"]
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
