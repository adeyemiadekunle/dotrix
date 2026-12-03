"""Property-based tests and formal finite-state proofs for backend security and planning invariants."""
from __future__ import annotations

import base64
import random
import subprocess
from types import SimpleNamespace

import pytest

from dotrix_backend.modules.execution.coding.environments import (
    MAX_VALUE,
    RESERVED,
    RESERVED_PREFIXES,
    SECRET_PARTS,
    check_variable,
    with_variables,
)
from dotrix_backend.modules.execution.coding.guard import (
    CI_CONFIG,
    CI_CONFIG_DIRS,
    ci_sensitive,
    leaks,
    needs_a_person,
    refused,
)
from dotrix_backend.modules.execution.coding.planning import parse_plan, task_order
from dotrix_backend.modules.workspace.workspaces.approval_modes import (
    ApprovalMode,
    cap_of,
    default_of,
    effective,
    goes_through,
    lowest,
    rank,
)
from dotrix_backend.modules.workspace.workspaces.models import Role, WorkspaceKind


def test_approval_mode_lattice_exhaustive_proof():
    """Exhaustively prove monotonicity, idempotence, pause-dominance, and permission-dominance across all 128 states."""
    modes = list(ApprovalMode)
    # 1. Meet-semilattice laws for `lowest`
    for a in modes:
        assert lowest(a, a) is a
        for b in modes:
            assert lowest(a, b) is lowest(b, a)
            assert rank(lowest(a, b)) <= rank(a)
            assert rank(lowest(a, b)) <= rank(b)
            for c in modes:
                assert lowest(lowest(a, b), c) is lowest(a, lowest(b, c))

    # 2. Exhaustive state-space check over every combination of workspace & member policy
    all_requested: list[ApprovalMode | None] = [None, *modes]
    all_caps: list[ApprovalMode | None] = [None, *modes]
    roles = [Role.OWNER, Role.GUEST]  # Owner has APPROVE_ACTIONS, Guest does not
    checked = 0
    for kind in (WorkspaceKind.PERSONAL, WorkspaceKind.TEAM):
        for paused in (False, True):
            for cap in all_caps:
                ws = SimpleNamespace(kind=kind, unattended_paused=paused, approval_mode_cap=cap)
                ws_cap = cap_of(ws)
                if paused:
                    assert ws_cap is ApprovalMode.MANUAL
                ws_default = default_of(ws)
                assert rank(ws_default) <= rank(ws_cap)
                for role in roles:
                    member = SimpleNamespace(role=role, grants=[], workspace=ws)
                    for req in all_requested:
                        eff = effective(req, member)
                        req_eff = req or ApprovalMode.MANUAL
                        assert rank(eff) <= rank(req_eff)
                        assert rank(eff) <= rank(ws_cap)
                        if paused:
                            assert eff is ApprovalMode.MANUAL
                        if role is Role.GUEST:
                            assert eff is ApprovalMode.MANUAL
                        assert goes_through(eff) == (eff in (ApprovalMode.ACCEPT_EDITS, ApprovalMode.AUTO))
                        checked += 1
    assert checked == 2 * 2 * 4 * 2 * 4


def test_guard_path_bypass_resistance_property():
    """Property: no separator, leading slash, ./, .. traversal, or case obfuscation bypasses refused() or ci_sensitive()."""
    rng = random.Random(2026)

    def randomize_case(s: str) -> str:
        return "".join(c.upper() if rng.random() < 0.5 else c.lower() for c in s)

    # Protected folders and root CI files
    protected_paths = (
        [f"{d}/workflows/ci.yml" for d in CI_CONFIG_DIRS]
        + list(CI_CONFIG)
        + [".dotrix/project.md", "sub/.dotrix/spec.md", ".git/config", "nested/.git/hooks/pre-commit"]
    )
    for base in protected_paths:
        variants = [
            base,
            f"./{base}",
            f"/{base}",
            f"a/../{base}",
            base.replace("/", "\\"),
            randomize_case(base),
            f"./{randomize_case(base).replace('/', chr(92))}",
        ]
        for variant in variants:
            assert refused(variant) is not None, f"guard.refused failed to reject obfuscated path {variant!r}"

    # Parent traversal is always refused
    for trav in ("../secret", "src/../../etc/passwd", "a\\..\\b"):
        assert refused(trav) is not None

    # CI-sensitive files always require human approval in every approval mode
    sample_sensitive = [
        "package.json",
        "apps/web/PACKAGE.JSON",
        "Makefile",
        "infra/makefile",
        "Dockerfile",
        "apps/backend/Dockerfile.prod",
        "apps/backend/pyproject.toml",
        ".husky/pre-commit",
        "apps/web/vitest.config.ts",
    ]
    for path in sample_sensitive:
        for variant in (path, f"./{path}", path.replace("/", "\\"), randomize_case(path)):
            assert ci_sensitive([variant]) == [variant], f"ci_sensitive missed {variant!r}"
            for mode in ("manual", "accept_edits", "auto"):
                wait, matched = needs_a_person(mode, [variant])
                assert wait is True
                assert matched == [variant]


def test_guard_leaks_detects_all_encoded_forms():
    """Property: leaks() detects any secret >= 16 bytes in raw, base64, unpadded base64, and urlsafe base64."""
    rng = random.Random(1337)
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_+/="
    for _ in range(100):
        secret = "".join(rng.choice(alphabet) for _ in range(rng.randint(16, 48)))
        raw = secret.encode()
        encodings = [
            secret,
            base64.b64encode(raw).decode(),
            base64.urlsafe_b64encode(raw).decode(),
            base64.b64encode(raw).rstrip(b"=").decode(),
        ]
        for enc in encodings:
            payload = f"diff --git a/x b/x\n+const k = '{enc}';\n"
            assert leaks(secret, payload) is True
        assert leaks(secret, "completely unrelated diff content") is False


def test_plan_dag_topological_bijection_and_cycle_rejection():
    """Property: task_order is a valid topological bijection on all DAGs, and parse_plan rejects all cyclic graphs."""
    import json

    rng = random.Random(77)

    # 1. Random DAGs (only edges from higher-numbered to lower-numbered nodes in a random permutation)
    for _ in range(150):
        n = rng.randint(1, 12)
        perm = list(range(1, n + 1))
        rng.shuffle(perm)
        pos_in_perm = {node: idx for idx, node in enumerate(perm)}
        tasks = []
        for i in range(1, n + 1):
            earlier = [j for j in range(1, n + 1) if pos_in_perm[j] < pos_in_perm[i]]
            deps = sorted(rng.sample(earlier, k=rng.randint(0, min(3, len(earlier)))))
            tasks.append({"title": f"Task {i}", "depends_on": deps})

        order = task_order(tasks)
        assert sorted(order) == list(range(1, n + 1))
        order_pos = {node: idx for idx, node in enumerate(order)}
        for i, task in enumerate(tasks, start=1):
            for dep in task["depends_on"]:
                assert order_pos[dep] < order_pos[i]

        plan_json = json.dumps(
            {
                "title": "Test Plan",
                "summary": "Generated DAG",
                "acceptance_criteria": [],
                "tasks": [{"title": t["title"], "depends_on": t["depends_on"]} for t in tasks],
            }
        )
        parsed = parse_plan(plan_json)
        assert len(parsed["tasks"]) == n

    # 2. Random cyclic graphs (guaranteed cycle of length 1..n)
    for _ in range(100):
        n = rng.randint(1, 10)
        cycle_len = rng.randint(1, n)
        cycle_nodes = rng.sample(range(1, n + 1), k=cycle_len)
        deps_map: dict[int, set[int]] = {i: set() for i in range(1, n + 1)}
        for idx, node in enumerate(cycle_nodes):
            nxt = cycle_nodes[(idx + 1) % cycle_len]
            deps_map[node].add(nxt)
        tasks = [{"title": f"Task {i}", "depends_on": sorted(deps_map[i])} for i in range(1, n + 1)]
        # task_order must terminate without emitting cyclic nodes
        order = task_order(tasks)
        assert len(order) < n
        # parse_plan must refuse the cycle
        plan_json = json.dumps(
            {
                "title": "Cyclic Plan",
                "summary": "Generated cyclic graph",
                "acceptance_criteria": [],
                "tasks": tasks,
            }
        )
        with pytest.raises(ValueError, match="cycle"):
            parse_plan(plan_json)


def test_environment_variable_safety_invariants():
    """Property: check_variable rejects every reserved/prefix/secret/multiline variant, and with_variables adds `--`."""
    for name in RESERVED:
        with pytest.raises(ValueError):
            check_variable(name.lower(), "safe")
    for prefix in RESERVED_PREFIXES:
        with pytest.raises(ValueError):
            check_variable(f"{prefix}CUSTOM", "safe")
    for part in SECRET_PARTS:
        for candidate in (part, f"APP_{part}", f"{part}_VALUE", f"my_{part.lower()}_x"):
            with pytest.raises(ValueError):
                check_variable(candidate, "safe")
    for bad_value in ("line1\nline2", "line1\rline2", "nul\x00byte", "x" * (MAX_VALUE + 1)):
        with pytest.raises(ValueError):
            check_variable("APP_ENV", bad_value)

    env = {"revision": 1, "enabled": True, "variables": {"NODE_ENV": "test"}}
    wrapped = with_variables(["-v", "echo", "hi"], env)
    assert wrapped == ["env", "--", "NODE_ENV=test", "-v", "echo", "hi"]
    ran = subprocess.run(with_variables(["sh", "-c", 'printf %s "$NODE_ENV"'], env), capture_output=True, text=True)
    assert (ran.returncode, ran.stdout) == (0, "test")
