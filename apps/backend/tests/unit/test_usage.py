from dotrix_backend.modules.intelligence.agents.usage import (
    TokenBudgetExceeded,
    TokenUsage,
    merge_breakdown,
)
from dotrix_engine.builtins import DEFAULT_RUN_TOKEN_BUDGET


def test_usage_accounts_for_reported_tokens_once_across_turn_steps():
    usage = TokenUsage(used=10, budget=40)
    usage.input_tokens, usage.output_tokens, usage.cached_input_tokens = 14, 8, 4
    usage.enter_stage("nova", "review")
    assert usage.used == 28
    tokens, breakdown = usage.take()
    assert tokens == {"input_tokens": 14, "output_tokens": 8, "cached_input_tokens": 4, "model_calls": 0}
    assert breakdown["stages"] == {"nova": "review"}
    assert usage.details()["input_tokens"] == 0
    assert usage.used == 28


def test_merge_breakdown_preserves_preexisting_usage_and_overrides_stage():
    merged = merge_breakdown(
        {"by_agent": {"nova": {"model_calls": 2}}, "files_read": {"a": 1}, "stages": {"nova": "plan"}},
        {"by_agent": {"nova": {"model_calls": 1}}, "files_read": {"a": 1}, "stages": {"nova": "review"}},
    )
    assert merged["by_agent"]["nova"]["model_calls"] == 3
    assert merged["files_read"]["a"] == 2
    assert merged["stages"]["nova"] == "review"


def test_token_budget_default_and_partial_reply_preserved():
    assert DEFAULT_RUN_TOKEN_BUDGET == 2_000_000
    exc = TokenBudgetExceeded(2_000_100, 2_000_000, partial_reply="Partial response")
    assert exc.used == 2_000_100
    assert exc.budget == 2_000_000
    assert exc.partial_reply == "Partial response"


def test_cached_prompt_reads_do_not_exhaust_run_budget():
    usage = TokenUsage(used=0, budget=250_000)
    usage.input_tokens = 408_452
    usage.cached_input_tokens = 337_568
    usage.output_tokens = 1_942
    assert usage.used == 72_826
    assert usage.used < usage.budget
