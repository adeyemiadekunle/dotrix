# Kai runtime rollback

Use the handoff switch when Nova-to-Kai delegation causes failures, duplicate or stalled work, or approval problems. It is an admission switch, not a way to change runtimes or stop an active process.

## Pause new Nova-to-Kai handoffs

1. Set `DOTRIX_NOVA_KAI_HANDOFFS_ENABLED=false` on **all API and worker replicas**. Roll them out with the new configuration and verify that no replica is still serving with the old setting. Settings load when a process starts; this is not a live toggle. During a mixed rollout, an old replica can still admit a handoff.
2. The switch blocks Nova's `spawn_coding`, `start_coding` (including follow-ups) and new assignments to Kai through Nova's issue-board tools. It applies regardless of local/cloud location or the conversation's approval mode.
3. Nova chat, planning, review, and direct user-initiated Code still work. Existing Kai runs, including queued and awaiting-approval ones, keep their normal approval, execution, publication and cancellation lifecycle. To prevent an admitted run from starting or continuing, reject or stop it explicitly. Do not approve pending work you intend to stop.

Don't use `DOTRIX_UNIFIED_CONVERSATION_DEFAULT` as a backend pause; it sets defaults for new projects. Don't set `DOTRIX_CHAT_DEFAULT_RUNTIME=deepagents` or `DOTRIX_CODING_AGENT=legacy` to roll back: those runtime paths are retired.

## Roll back unified `fx acp` admission

1. Set `DOTRIX_ONE_AGENT_ACP=false` (and optionally `DOTRIX_ONE_AGENT_SUBAGENTS_ENABLED=false`) on **all API and worker replicas**.
2. New interactive Project Chat conversations route back to embedded `libfx` (`ChatRuntime.FX`), while existing `fx_acp` and `fx` threads continue on their recorded `chat_runtime` without losing approvals, outcomes, or workspace state.
3. Retired role profiles (`agent_definitions` and `my-agents`) and new retired-role automations become writable again whenever `DOTRIX_ONE_AGENT_ACP=false`.

## Check legacy drain before retiring adapters

- Query `GET /v1/admin/observe/legacy-drain` in the admin console to inspect platform-wide aggregate counts (no user messages or briefs):
  - `active_chat_runs_by_runtime` (`fx_acp`, `fx`, `deepagents`) and `recent_chat_runs_by_runtime`
  - `active_legacy_non_chat_runs` (active non-chat runs such as daily briefings on `fx`/`deepagents`)
  - `active_specialist_runs`, `active_acp_subagents`, and `queued_acp_subagents`
  - `active_automations_on_retired_roles`, `active_legacy_automations` (all enabled automations, including `Auto`/`project-manager`, until automation execution moves off embedded `fx`), `custom_agent_definitions`, and `retired_role_preferences`
  - `ready_to_retire_legacy_chat`: `true` once zero active `fx`/`deepagents` chat runs, zero active legacy non-chat runs, zero active specialist runs, and zero enabled legacy automations remain.

## Drain safely

- Preserve the current FX host and coding image, run/dispatch records, and journals. Do not delete history or queue records, or blindly re-enqueue work.
- After restarting workers, let normal lease recovery reconcile interrupted work. Check GitHub and the run/activity record before manually retrying an uncertain push, PR, or tool call.
- If the incident also affects direct Code, all FX chat, or work already admitted, this switch is not sufficient. Escalate to the release operator to contain the affected path and, if needed, select the last known-good **FX** release. Check its schema and stored run/journal compatibility before changing images.

## Rehearse in staging

1. Before pausing, create a disposable Nova handoff that waits for approval and identify an active or queued test run.
2. Pause handoffs. In Build mode, ask Nova to start Kai and to assign an issue to Kai. Verify there is no new coding run, dispatch or Kai assignment. Verify a plain Nova reply and a direct Kai start still work.
3. Approve the pending disposable run and confirm it can complete. Stop a second admitted run and check that it cannot publish afterward. Check worker recovery if restarting interrupted a run.
4. Set the flag to `true` (or remove it) on API and workers and roll them out again. Start one fresh Nova handoff and check that it follows the usual permissions and approval flow. No queued request is recreated automatically by turning the switch back on.
