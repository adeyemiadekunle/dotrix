from dotrix_backend.modules.intelligence.agents.usage import TokenUsage, merge_breakdown


def test_usage_accounts_for_reported_tokens_once_across_turn_steps():
    usage = TokenUsage(used=10, budget=40)
    usage.input_tokens, usage.output_tokens, usage.cached_input_tokens = 14, 8, 4
    usage.enter_stage("nova", "review")
    assert usage.used == 32
    tokens, breakdown = usage.take()
    assert tokens == {"input_tokens": 14, "output_tokens": 8, "cached_input_tokens": 4, "model_calls": 0}
    assert breakdown["stages"] == {"nova": "review"}
    assert usage.details()["input_tokens"] == 0
    assert usage.used == 32


def test_merge_breakdown_preserves_preexisting_usage_and_overrides_stage():
    merged = merge_breakdown(
        {"by_agent": {"nova": {"model_calls": 2}}, "files_read": {"a": 1}, "stages": {"nova": "plan"}},
        {"by_agent": {"nova": {"model_calls": 1}}, "files_read": {"a": 1}, "stages": {"nova": "review"}},
    )
    assert merged["by_agent"]["nova"]["model_calls"] == 3
    assert merged["files_read"]["a"] == 2
    assert merged["stages"]["nova"] == "review"
