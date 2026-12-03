"""What a machine gives coding runs: how many work at once (RunSlots), and the settings that size them."""
import asyncio

import pytest

from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.execution.coding.slots import RunSlots, Stopped


def _settings(**values) -> Settings:
    base = {"database_url": "postgresql+asyncpg://localhost/unused", "jwt_secret": "x" * 40}
    return Settings(**{**base, **values})  # type: ignore[arg-type]


async def _never_stopped() -> bool:
    return False


async def test_without_a_limit_runs_never_wait() -> None:
    slots, waited = RunSlots(0), []

    async def wait() -> None:
        waited.append(True)

    async with slots.take(on_wait=wait, stopped=_never_stopped), slots.take(on_wait=wait, stopped=_never_stopped):
        pass
    assert waited == []


async def test_the_default_cloud_capacity_runs_two_turns_and_queues_the_third() -> None:
    slots = RunSlots(_settings().coding_max_runs, poll_seconds=0.01)
    waiting, entered = asyncio.Event(), asyncio.Event()

    async def on_wait() -> None:
        waiting.set()

    async def third() -> None:
        async with slots.take(on_wait=on_wait, stopped=_never_stopped):
            entered.set()

    task = None
    try:
        async with asyncio.timeout(2):
            async with slots.take(on_wait=on_wait, stopped=_never_stopped), slots.take(on_wait=on_wait, stopped=_never_stopped):
                task = asyncio.create_task(third())
                await waiting.wait()
                assert not entered.is_set()
            await task
            assert entered.is_set()
    finally:
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def test_a_run_past_the_limit_waits_for_a_free_sandbox_and_says_so() -> None:
    slots, order = RunSlots(1, poll_seconds=0.01), []

    async def run(name: str, hold: asyncio.Event | None = None) -> None:
        async def wait() -> None:
            order.append(f"{name} waits")

        async with slots.take(on_wait=wait, stopped=_never_stopped):
            order.append(f"{name} works")
            if hold is not None:
                await hold.wait()

    hold = asyncio.Event()
    first = asyncio.create_task(run("a", hold))
    await asyncio.sleep(0.01)
    second = asyncio.create_task(run("b"))
    await asyncio.sleep(0.05)
    assert order == ["a works", "b waits"]
    hold.set()
    await asyncio.gather(first, second)
    assert order == ["a works", "b waits", "b works"]


async def test_a_waiting_run_can_be_stopped_and_frees_nothing_it_never_had() -> None:
    slots, stop = RunSlots(1, poll_seconds=0.01), asyncio.Event()

    async def stopped() -> bool:
        return stop.is_set()

    async def nothing() -> None:
        return None

    async with slots.take(on_wait=nothing, stopped=_never_stopped):
        waiting = asyncio.create_task(slots.take(on_wait=nothing, stopped=stopped).__aenter__())
        await asyncio.sleep(0.03)
        stop.set()
        with pytest.raises(Stopped):
            await waiting
    async with slots.take(on_wait=nothing, stopped=_never_stopped):  # the one slot is free again
        pass


def test_a_blank_setting_is_unset_except_where_empty_is_a_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    # Compose passes a variable left blank as "": it means the default, never an invalid value.
    for name in ("DOTRIX_CODING_FORK_OWNER", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("DOTRIX_EMBEDDING_MODEL", "")  # empty: search by keywords only
    settings = _settings()
    assert (settings.coding_fork_owner, settings.anthropic_api_key) == (None, None)
    assert settings.embedding_model == ""
