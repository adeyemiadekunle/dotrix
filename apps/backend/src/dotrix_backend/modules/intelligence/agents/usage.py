"""Token usage of an agent run, counted from every model call it makes (feeds FR-28 spend
limits, and shows when a model stopped early: an empty reply with zero output tokens).

Besides the totals, a run keeps a breakdown for owners and admins: tokens by agent (the PM
and each specialist) and by pipeline stage (`agent/stage`), what each tool returned (tool results are re-sent with every later
call, so a big result is paid for many times), and which files were read. And a budget: a
run stops before a model call once it has used its token budget.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

MAX_FILES_LISTED = 50


class TokenBudgetExceeded(Exception):  # noqa: N818 - reads better where it's caught
    def __init__(self, used: int, budget: int, *, partial_reply: str | None = None) -> None:
        super().__init__(f"Token budget reached: {used:,} of {budget:,} tokens used")
        self.used, self.budget = used, budget
        self.partial_reply = partial_reply


def billable_tokens(input_tokens: int, output_tokens: int, cached_input_tokens: int = 0) -> int:
    """Uncached input + output tokens counted toward a run's token budget."""
    return max(0, (input_tokens or 0) - (cached_input_tokens or 0)) + (output_tokens or 0)


class TokenUsage:
    """Usage reported by the FX host, plus the run's local budget and stage data."""

    def __init__(self, *, budget: int | None = None, used: int = 0, stages: dict[str, str] | None = None) -> None:
        self.budget = budget or None
        self.used_before = used
        self.fx_baseline: dict[str, int] = {}
        self.reported_fields: set[str] = set()
        self.stages = dict(stages or {})
        # The step's web use (dotrix_engine.web.WebUsage: run totals, seeded from earlier steps).
        self.web: Any = None
        self._reset()

    def _reset(self) -> None:
        self.input_tokens = 0
        self.output_tokens = 0
        # Input tokens the provider served from its prompt cache (billed at a fraction): the
        # part of each prompt that repeats, like the instructions and the context pack.
        self.cached_input_tokens = 0
        # Each call re-sends the whole prompt, so fewer steps is the other big saving.
        self.model_calls = 0
        self.by_agent: dict[str, dict[str, int]] = defaultdict(
            lambda: {"input_tokens": 0, "output_tokens": 0, "model_calls": 0}
        )
        # Keyed "agent/stage": the calls each agent made while in a pipeline stage.
        self.by_stage: dict[str, dict[str, int]] = defaultdict(
            lambda: {"input_tokens": 0, "output_tokens": 0, "model_calls": 0}
        )
        self.tools: dict[str, dict[str, int]] = defaultdict(lambda: {"calls": 0, "result_tokens": 0})
        self.files_read: dict[str, int] = defaultdict(int)

    # The stage each agent is in, from its `stage` calls (kept across steps of a run).
    stages: dict[str, str]

    def enter_stage(self, agent: str, stage: str) -> None:
        self.stages[agent] = stage

    @property
    def used(self) -> int:
        return self.used_before + billable_tokens(self.input_tokens, self.output_tokens, self.cached_input_tokens)

    # -- model calls -------------------------------------------------------------------

    # -- reporting ---------------------------------------------------------------------

    def details(self) -> dict[str, int]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "model_calls": self.model_calls,
        }

    def breakdown(self) -> dict[str, Any]:
        """This step's breakdown, in the shape stored on the run (`merge_breakdown`)."""
        return {
            "by_agent": {name: dict(counts) for name, counts in self.by_agent.items()},
            "by_stage": {name: dict(counts) for name, counts in self.by_stage.items()},
            "tools": {name: dict(counts) for name, counts in self.tools.items()},
            "files_read": dict(self.files_read),
            "stages": dict(self.stages),
            **({"web": {"searches": self.web.searches, "fetches": self.web.fetches, "credits": self.web.credits,
                        "flagged": list(self.web.flagged)}} if self.web is not None else {}),
        }

    def take(self) -> tuple[dict[str, int], dict[str, Any]]:
        """The totals and the breakdown so far, starting again from zero, so what's already
        recorded on the run isn't added twice."""
        details, breakdown = self.details(), self.breakdown()
        self.used_before += billable_tokens(self.input_tokens, self.output_tokens, self.cached_input_tokens)
        self._reset()
        return details, breakdown


def merge_breakdown(stored: dict[str, Any] | None, step: dict[str, Any]) -> dict[str, Any]:
    """A run's breakdown with one more step's added (runs resume after approvals)."""
    merged: dict[str, Any] = {"by_agent": {}, "by_stage": {}, "tools": {}, "files_read": {}}
    for part in ("by_agent", "by_stage", "tools"):
        for source in ((stored or {}).get(part) or {}, step.get(part) or {}):
            for name, counts in source.items():
                into = merged[part].setdefault(name, {})
                for key, value in counts.items():
                    into[key] = into.get(key, 0) + int(value)
    for source in ((stored or {}).get("files_read") or {}, step.get("files_read") or {}):
        for path, times in source.items():
            merged["files_read"][path] = merged["files_read"].get(path, 0) + int(times)
    # Where each agent is now: the latest step's word wins.
    merged["stages"] = {**((stored or {}).get("stages") or {}), **(step.get("stages") or {})}
    # Web use is kept as run totals (each step starts from the last), so the latest wins.
    if web := step.get("web") or (stored or {}).get("web"):
        merged["web"] = web
    if len(merged["files_read"]) > MAX_FILES_LISTED:
        top = sorted(merged["files_read"].items(), key=lambda item: -item[1])[:MAX_FILES_LISTED]
        merged["files_read"] = dict(top)
    return merged
