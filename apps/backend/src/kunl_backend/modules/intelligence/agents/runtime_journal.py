"""Lease-fenced, encrypted journal records for a single bound fx run.

The journal is opaque to Dotrix. A session binding identifies one run and its
runtime configuration; the run row serializes journal updates with lease changes.
This store does not itself schedule agents or authorize replay of tool effects.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from kunl_backend.core.crypto import Secrets
from kunl_backend.core.errors import Conflict, Forbidden, Unprocessable
from kunl_engine.contracts import PM_HANDLE
from kunl_engine.runtimes.contracts import RuntimeJournalSnapshot, validate_session

from .models import AgentRun, AgentRuntimeBinding, AgentRuntimeCheckpoint, AgentRuntimeJournal
from .runtime_sessions import RuntimeIdentity, admit_runtime_run, admit_workspace_runtime_run
from .storage_backend import SessionFactory
from .usage import TokenBudgetExceeded, billable_tokens, merge_breakdown

MAX_RECORD_BYTES = 2 * 1024 * 1024
MAX_CHECKPOINT_BYTES = 8 * 1024 * 1024
MAX_JOURNAL_BYTES = 8 * 1024 * 1024
MAX_METERED_TOOLS = 1024


class JournalFenced(Conflict):
    """A different writer advanced the journal after this writer loaded it."""

    code = "runtime_journal_fenced"


def _cursor(value: str | None, *, nullable: bool) -> int:
    if value is None and nullable:
        return 0
    if (not isinstance(value, str) or len(value) > 19 or not value.isascii()
            or not value.isdecimal() or value.startswith("0")):
        raise Unprocessable("Invalid runtime journal cursor")
    number = int(value)
    if not 1 <= number < 2**63:
        raise Unprocessable("Invalid runtime journal cursor")
    return number


def _encrypt(secrets: Secrets, data: bytes) -> str:
    return secrets.encrypt(base64.b64encode(data).decode("ascii"))


def _decrypt(secrets: Secrets, encrypted: str, size: int) -> bytes:
    plain = secrets.decrypt(encrypted)
    if plain is None:
        raise Conflict("The runtime journal cannot be decrypted with the configured keys")
    try:
        data = base64.b64decode(plain, validate=True)
    except (ValueError, binascii.Error):
        raise Conflict("The runtime journal is invalid") from None
    if len(data) != size:
        raise Conflict("The runtime journal is invalid")
    return data


class RuntimeJournal:
    def __init__(self, sessions: SessionFactory, secrets: Secrets, *, workspace_id: uuid.UUID, run_id: uuid.UUID,
                 token: int, session_id: str, identity: RuntimeIdentity, workspace_scope: bool = False):
        if identity.runtime != "fx":
            raise ValueError("This journal is for fx sessions")
        validate_session(session_id, "journal")
        self.sessions, self.secrets = sessions, secrets
        self.workspace_id, self.run_id, self.token = workspace_id, run_id, token
        self.session_id, self.identity = session_id, identity
        self.workspace_scope = workspace_scope

    async def _binding(self, session: AsyncSession) -> tuple[AgentRun, AgentRuntimeBinding]:
        if self.workspace_scope:
            run, _ = await admit_workspace_runtime_run(session, self.workspace_id, self.run_id, self.token)
        else:
            run = await admit_runtime_run(session, self.workspace_id, self.run_id, self.token)
        binding = await session.scalar(select(AgentRuntimeBinding).where(
            AgentRuntimeBinding.workspace_id == self.workspace_id, AgentRuntimeBinding.run_id == self.run_id,
        ).with_for_update())
        if (binding is None or binding.session_id != self.session_id or binding.runtime != self.identity.runtime
                or binding.runtime_version != self.identity.version or binding.config_digest != self.identity.config_digest):
            raise Forbidden("The runtime journal is not bound to this run and configuration")
        return run, binding

    async def prepare_meter(self, *, legacy: bool) -> None:
        """Tag a new bound run before its first provider call."""
        async with self.sessions() as session:
            run, _ = await self._binding(session)
            if "fx_meter" not in (run.usage or {}):
                run.usage = {**(run.usage or {}), "fx_meter": {"incomplete": legacy}}
                await session.commit()

    async def meter_model(self, operation: str, call_id: str, fields: dict | None,
                          reply_observation: dict | None = None) -> None:
        """Serialize the outbound reservation and settlement with cancellation and lease changes."""
        try:
            if not isinstance(call_id, str) or str(uuid.UUID(call_id)) != call_id:
                raise ValueError
        except ValueError:
            raise Unprocessable("Invalid model request identifier") from None
        async with self.sessions() as session:
            run, _ = await self._binding(session)
            usage = dict(run.usage or {})
            meter = dict(usage["fx_meter"])
            speaker = run.agent or PM_HANDLE
            counts = {"input_tokens": 0, "output_tokens": 0, "model_calls": 0}
            if operation == "model_begin":
                if call_id in (meter.get("pending"), meter.get("last")):
                    raise Conflict("This model request has already been reserved")
                used = billable_tokens(run.input_tokens or 0, run.output_tokens or 0, run.cached_input_tokens or 0)
                if run.token_budget and used >= run.token_budget:
                    raise TokenBudgetExceeded(used, run.token_budget)
                if run.token_budget and (meter.get("pending") or meter["incomplete"]):
                    raise Conflict(
                        "The previous model request has unconfirmed usage. Use a model that reports usage or clear "
                        "the budget in Settings → Agents before starting a new run"
                    )
                if meter.get("pending"):
                    meter["incomplete"] = True
                meter["pending"] = call_id
                run.model_calls = (run.model_calls or 0) + 1
                counts["model_calls"] = 1
            elif operation == "model_end":
                if meter.get("last") == call_id:
                    return
                if meter.get("pending") != call_id:
                    raise Conflict("The model request is no longer pending")
                meter.update(pending=None, last=call_id)
                if isinstance(reply_observation, dict):
                    turn = reply_observation.get("turn")
                    empty = reply_observation.get("empty")
                    if turn in (str(run.id), f"{run.id}.empty-reply") and type(empty) is bool:
                        empty_turns = set(usage.get("fx_empty_turns", ()))
                        if empty:
                            empty_turns.add(turn)
                        else:
                            empty_turns.discard(turn)
                        usage["fx_empty_turns"] = sorted(empty_turns)
                        if turn == f"{run.id}.empty-reply":
                            usage["fx_reply_only_terminal"] = turn
                source = fields if isinstance(fields, dict) else {}
                reported = set(usage.get("fx_usage_fields", []))
                present = set()
                for key, fields_in in (
                    ("input_tokens", ("inputTokens",)),
                    ("output_tokens", ("outputTokens",)),
                    ("cached_input_tokens", ("cachedReadTokens", "cacheReadTokens")),
                ):
                    value = next((source[f] for f in fields_in if f in source), None)
                    if type(value) is int and 0 <= value < 2**31:
                        setattr(run, key, (getattr(run, key) or 0) + value)
                        present.add(key)
                        if key in counts:
                            counts[key] = value
                if not {"input_tokens", "output_tokens"} <= present:
                    meter["incomplete"] = True
                usage["fx_usage_fields"] = sorted(reported | present)
            else:
                raise Unprocessable("Invalid model usage operation")
            usage["fx_meter"] = meter
            stage = (usage.get("stages") or {}).get(speaker)
            step = {"by_agent": {speaker: counts}, "by_stage": {f"{speaker}/{stage}": counts} if stage else {}}
            run.usage = {**usage, **merge_breakdown(usage, step)}
            self._lease(run)
            await session.commit()

    async def record_tool(self, name: str, execution_id: str, result_bytes: int,
                          file_path: str | None, stage: str | None) -> None:
        """Record scoped tool observations once across approval or delegation replay."""
        key = hashlib.sha256(execution_id.encode()).hexdigest()
        async with self.sessions() as session:
            run, _ = await self._binding(session)
            usage = dict(run.usage or {})
            seen = dict(usage.get("fx_tool_meter", {}))
            # This estimates size, not provider tokens; no tool output is kept.
            size = (result_bytes + 3) // 4
            prior = seen.get(key)
            if prior is None and len(seen) >= MAX_METERED_TOOLS:
                return
            if prior is not None and size <= prior:
                return
            seen[key] = size
            step = {
                "tools": {name: {"calls": int(prior is None), "result_tokens": size - (prior or 0)}},
                "files_read": {file_path: 1} if file_path and prior is None else {},
                "stages": {(run.agent or PM_HANDLE): stage} if stage and prior is None else {},
            }
            run.usage = {**usage, **merge_breakdown(usage, step), "fx_tool_meter": seen}
            self._lease(run)
            await session.commit()

    async def _state(self, session: AsyncSession, binding: AgentRuntimeBinding) -> tuple[int, int, AgentRuntimeCheckpoint | None]:
        """The journal's head, the bytes of the records still stored, and the checkpoint.

        A checkpoint prunes the records it replaces, so the head is the later of the last
        stored record and the checkpoint's cursor, never the stored records alone.
        """
        last, total = (await session.execute(select(
            func.coalesce(func.max(AgentRuntimeJournal.sequence), 0),
            func.coalesce(func.sum(AgentRuntimeJournal.byte_count), 0),
        ).where(AgentRuntimeJournal.workspace_id == self.workspace_id,
                AgentRuntimeJournal.binding_id == binding.id))).one()
        checkpoint = await session.scalar(select(AgentRuntimeCheckpoint).where(
            AgentRuntimeCheckpoint.workspace_id == self.workspace_id, AgentRuntimeCheckpoint.binding_id == binding.id,
        ))
        return max(last, checkpoint.through if checkpoint else 0), total, checkpoint

    @staticmethod
    def _lease(run: AgentRun) -> None:
        if run.lease_expires_at is None or run.lease_expires_at <= datetime.now(UTC):
            raise Conflict("The run no longer owns this work")

    async def load(self) -> RuntimeJournalSnapshot:
        async with self.sessions() as session:
            run, binding = await self._binding(session)
            _, _, checkpoint = await self._state(session, binding)
            start = checkpoint.through if checkpoint else 0
            rows = list(await session.scalars(select(AgentRuntimeJournal).where(
                AgentRuntimeJournal.workspace_id == self.workspace_id, AgentRuntimeJournal.binding_id == binding.id,
                AgentRuntimeJournal.sequence > start,
            ).order_by(AgentRuntimeJournal.sequence)))
            records = []
            for row in rows:
                if row.sequence != start + 1:
                    raise Conflict("The runtime journal has a missing record")
                start = row.sequence
                records.append((str(row.sequence), _decrypt(self.secrets, row.encrypted, row.byte_count)))
            saved = ((str(checkpoint.through), _decrypt(self.secrets, checkpoint.encrypted, checkpoint.byte_count))
                     if checkpoint else None)
            self._lease(run)
            usage = run.usage or {}
            return RuntimeJournalSnapshot(saved, tuple(records), tuple(usage.get("fx_empty_turns", ())),
                                          usage.get("fx_reply_only_terminal"))

    async def append(self, *, expected: str | None, idempotency_key: str, data: bytes) -> str:
        cursor = _cursor(expected, nullable=True)
        if not isinstance(idempotency_key, str) or not 1 <= len(idempotency_key) <= 200:
            raise Unprocessable("Invalid runtime journal idempotency key")
        if not isinstance(data, bytes) or not 1 <= len(data) <= MAX_RECORD_BYTES:
            raise Unprocessable("Invalid runtime journal record size")
        async with self.sessions() as session:
            run, binding = await self._binding(session)
            existing = await session.scalar(select(AgentRuntimeJournal).where(
                AgentRuntimeJournal.workspace_id == self.workspace_id, AgentRuntimeJournal.binding_id == binding.id,
                AgentRuntimeJournal.idempotency_key == idempotency_key,
            ))
            if existing:
                if (existing.expected_sequence != cursor or existing.byte_count != len(data)
                        or not hmac.compare_digest(_decrypt(self.secrets, existing.encrypted, existing.byte_count), data)):
                    raise Conflict("The runtime journal idempotency key was reused for another record")
                self._lease(run)
                return str(existing.sequence)
            head, total, checkpoint = await self._state(session, binding)
            if cursor != head or head >= 2**63 - 1:
                raise JournalFenced("The runtime journal has advanced")
            checkpoint_bytes = checkpoint.byte_count if checkpoint else 0
            if total + checkpoint_bytes + len(data) > MAX_JOURNAL_BYTES:
                raise Unprocessable("The runtime journal has reached its size limit")
            record = AgentRuntimeJournal(workspace_id=self.workspace_id, binding_id=binding.id, sequence=head + 1,
                                         expected_sequence=cursor, idempotency_key=idempotency_key,
                                         encrypted=_encrypt(self.secrets, data),
                                         byte_count=len(data), created_at=datetime.now(UTC))
            session.add(record)
            self._lease(run)
            await session.commit()
            return str(record.sequence)

    async def save_checkpoint(self, *, through: str, data: bytes) -> None:
        cursor = _cursor(through, nullable=False)
        if not isinstance(data, bytes) or not 1 <= len(data) <= MAX_CHECKPOINT_BYTES:
            raise Unprocessable("Invalid runtime checkpoint size")
        async with self.sessions() as session:
            run, binding = await self._binding(session)
            head, _, checkpoint = await self._state(session, binding)
            if checkpoint and cursor <= checkpoint.through:
                if (cursor == checkpoint.through and len(data) == checkpoint.byte_count
                        and hmac.compare_digest(_decrypt(self.secrets, checkpoint.encrypted, checkpoint.byte_count), data)):
                    self._lease(run)
                    return
                raise JournalFenced("The runtime checkpoint has advanced")
            if cursor > head:
                raise Unprocessable("Invalid runtime checkpoint cursor or size")
            # What stays once this checkpoint replaces the records up to its cursor: the records after
            # it, and the checkpoint itself. A journal near its limit is when a checkpoint is needed most.
            kept = await session.scalar(select(func.coalesce(func.sum(AgentRuntimeJournal.byte_count), 0)).where(
                AgentRuntimeJournal.workspace_id == self.workspace_id, AgentRuntimeJournal.binding_id == binding.id,
                AgentRuntimeJournal.sequence > cursor,
            ))
            if kept + len(data) > MAX_JOURNAL_BYTES:
                raise Unprocessable("Invalid runtime checkpoint cursor or size")
            encrypted = _encrypt(self.secrets, data)
            if checkpoint is None:
                checkpoint = AgentRuntimeCheckpoint(workspace_id=self.workspace_id, binding_id=binding.id,
                                                    through=cursor, encrypted=encrypted,
                                                    byte_count=len(data), created_at=datetime.now(UTC))
                session.add(checkpoint)
            else:
                checkpoint.through, checkpoint.encrypted = cursor, encrypted
                checkpoint.byte_count, checkpoint.created_at = len(data), datetime.now(UTC)
            await session.execute(delete(AgentRuntimeJournal).where(
                AgentRuntimeJournal.workspace_id == self.workspace_id, AgentRuntimeJournal.binding_id == binding.id,
                AgentRuntimeJournal.sequence <= cursor))
            self._lease(run)
            await session.commit()
