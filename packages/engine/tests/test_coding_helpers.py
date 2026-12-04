"""Kai's helpers (`fx` agent profiles): one definition, the same workers everywhere."""

from dotrix_engine.coding_helpers import (
    AT_ONCE,
    HELPERS_RULE,
    READ,
    RUNNER_AT_ONCE,
    WORKERS,
    helper_share,
    workers,
)


def test_a_turn_that_runs_no_commands_gets_only_the_workers_that_read() -> None:
    assert [w["name"] for w in workers()] == ["explorer", "tester", "triage", "reviewer"]
    assert [w["name"] for w in workers(commands=False)] == ["explorer", "reviewer"]
    assert all(set(w["tools"]) <= set(READ) for w in workers(commands=False))


def test_a_turn_gets_what_is_left_of_its_runner_s_helpers_and_never_none() -> None:
    """Three helpers for a turn alone, at most six across a runner's turns (one kept for each that may still start),
    and one at least: only a runner coding more than six turns at once goes past six."""
    assert (AT_ONCE, RUNNER_AT_ONCE) == (3, 6)

    def shares(parallel: int) -> list[int]:
        taken, out = 0, []
        for started in range(parallel):
            out.append(helper_share(taken, parallel - started - 1))
            taken += out[-1]
        return out

    assert [shares(n) for n in (1, 2, 3, 4)] == [[3], [3, 3], [3, 2, 1], [3, 1, 1, 1]]
    assert all(sum(shares(n)) <= RUNNER_AT_ONCE for n in range(1, 7)) and shares(8) == [1] * 8
    assert "At most three at a time" in HELPERS_RULE and "at most one of them running" in HELPERS_RULE


def test_a_session_s_tuning_gives_workers_their_own_model_and_level() -> None:
    tuned = workers(tuning={"explorer": {"model": "anthropic:claude-haiku-5-5", "effort": "low"}, "tester": {"effort": "high"},
                            "nobody": {"model": "x:y"}})
    by_name = {w["name"]: w for w in tuned}
    assert (by_name["explorer"]["model"], by_name["explorer"]["effort"]) == ("anthropic:claude-haiku-5-5", "low")
    assert "model" not in by_name["tester"] and by_name["tester"]["effort"] == "high"
    assert "model" not in by_name["reviewer"] and "nobody" not in by_name
    assert "model" not in WORKERS[0]  # the definitions themselves are left alone


def test_triage_reproduces_with_the_shell_and_is_left_out_of_a_turn_without_commands() -> None:
    triage = next(w for w in WORKERS if w["name"] == "triage")
    assert triage["tools"][0] == "shell" and "edit_file" not in triage["tools"]
    assert "triage" not in [w["name"] for w in workers(commands=False)]
