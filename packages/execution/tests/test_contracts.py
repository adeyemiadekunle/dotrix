from dotrix_execution import (
    CheckpointPatch,
    CodingEngine,
    CodingEngineKind,
    ExecResult,
    ExecutionUsage,
    NetworkPolicySpec,
    SandboxHandle,
    SandboxKind,
    SandboxProvider,
    SandboxSpec,
    SliceWorkspaceSpec,
    TurnMode,
    TurnRequest,
    TurnResult,
    WorkspaceCheckout,
)


class _DummyProvider:
    kind = SandboxKind.CLOUDFLARE

    async def acquire(self, spec: SandboxSpec) -> SandboxHandle:
        return SandboxHandle(
            provider=self.kind,
            sandbox_id="sbx-1",
            workdir=spec.workdir,
            slice_id=spec.slice_id,
        )

    async def exec(
        self, handle: SandboxHandle, command: list[str], *, timeout_seconds: int = 60
    ) -> ExecResult:
        return ExecResult(exit_code=0, stdout="ok", stderr="")

    async def release(self, handle: SandboxHandle, *, keep_warm: bool = False) -> None:
        return None


class _DummyEngine:
    name = "fx"
    supports_steering = True

    async def run_turn(self, request: TurnRequest, *, on_event=None) -> TurnResult:
        return TurnResult(
            status="completed",
            usage=ExecutionUsage(provider=SandboxKind.DOCKER_CLOUD, sandbox_seconds=1.5),
        )

    async def cancel(self, run_id: str) -> None:
        return None


def test_protocols_are_runtime_checkable():
    assert isinstance(_DummyProvider(), SandboxProvider)
    assert isinstance(_DummyEngine(), CodingEngine)


def test_swarm_and_usage_contracts_preserve_single_session_defaults():
    checkout = WorkspaceCheckout(
        repo_full_name="acme/app",
        base_branch="main",
        base_commit="a" * 40,
        workdir="/sandbox/repo",
    )
    slice_spec = SliceWorkspaceSpec(session_id="sess-1", checkout=checkout, slice_id="api")
    spec = SandboxSpec(
        session_id="sess-1",
        run_id="run-1",
        network=NetworkPolicySpec(mode="restricted", allowed_hosts=("api.github.com",)),
        slice_id=slice_spec.slice_id,
    )
    req = TurnRequest(
        run_id="run-1",
        session_id="sess-1",
        engine="fx",
        model="gpt-5",
        provider="openai",
        prompt="Run tests",
        mode=TurnMode.BUILD,
    )
    patch = CheckpointPatch(
        run_id="run-1",
        base_commit="a" * 40,
        patch_sha256="b" * 64,
        size_bytes=512,
    )
    assert spec.slice_id == "api"
    assert req.mode is TurnMode.BUILD
    assert patch.size_bytes == 512
    assert "docker" not in {kind.value for kind in SandboxKind}
    assert CodingEngineKind.ANTIGRAVITY == "antigravity"
