from __future__ import annotations

import importlib.util
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "reconcile_coding_usage.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("reconcile_coding_usage", SCRIPT_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_summarize_report_aggregates_totals_and_flags_orphans():
    mod = _load_module()
    report = mod.summarize_report(
        run_rows=[
            ("pr_opened", "cloud", 3, 1200, 450, 0.25124, 0),
            ("failed", "cloud", 2, 500, 100, 0.04, 1),
            ("recovery_required", "cloud", 1, 300, 0, None, 1),
            ("stopped", "local", 1, 100, 20, None, 1),
        ],
        sandbox_rows=[
            ("warm", True, 2),
            ("idle", True, 1),
            ("closed", True, 1),
            ("closed", False, 4),
        ],
    )

    assert report["totals"] == {
        "runs": 7,
        "input_tokens": 2100,
        "output_tokens": 570,
        "reported_cost_usd": 0.2912,
        "runs_missing_cost": 3,
        "recovery_required_runs": 1,
        "potential_orphan_sandboxes": 1,
    }
    assert report["sessions_by_state"] == {"closed": 5, "idle": 1, "warm": 2}
    assert "rejected" not in mod.EXECUTED_TERMINAL_STATUSES
    assert report["by_status_and_location"]["pr_opened:cloud"]["reported_cost_usd"] == 0.2512
    assert report["by_status_and_location"]["recovery_required:cloud"]["runs_missing_cost"] == 1


def test_summarize_report_empty():
    mod = _load_module()
    report = mod.summarize_report(run_rows=[], sandbox_rows=[])

    assert report["totals"] == {
        "runs": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "reported_cost_usd": 0.0,
        "runs_missing_cost": 0,
        "recovery_required_runs": 0,
        "potential_orphan_sandboxes": 0,
    }
    assert report["by_status_and_location"] == {}
    assert report["sessions_by_state"] == {}


def test_build_filters_handles_optional_workspace_and_dates():
    mod = _load_module()
    ws = uuid.uuid4()
    since = datetime(2026, 12, 1, tzinfo=UTC)
    until = datetime(2026, 12, 18, tzinfo=UTC)

    where, params = mod._build_filters(workspace_id=None, since=None, until=None)
    assert where == ""
    assert params == {}

    where, params = mod._build_filters(workspace_id=ws, since=since, until=until)
    assert "workspace_id = :workspace_id" in where
    assert "created_at >= :since" in where
    assert "created_at < :until" in where
    assert params == {"workspace_id": str(ws), "since": since, "until": until}
