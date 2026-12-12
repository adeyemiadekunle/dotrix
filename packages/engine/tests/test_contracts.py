"""Agent contracts: validation, permission policies, tools, outputs, and role helpers."""
import asyncio

import pytest
from pydantic import ValidationError

from dotrix_engine import permissions
from dotrix_engine.builtins import BUILTIN_HANDLES, builtin, builtin_specs
from dotrix_engine.catalog import action_for
from dotrix_engine.contracts import AgentPolicy, AgentSpec
from dotrix_engine.outputs import result_instructions, result_tool, stage_tool
from dotrix_engine.permissions import Access
from dotrix_engine.pipelines import instructions as pipeline_instructions
from dotrix_engine.prompts import role_for_agent_name
from dotrix_engine.work_modes import planning_spec

PATHS = [
    "project.md", "docs/README.md", "vision.md", "roadmap.md", "current-state.md",
    "requirements/modules/drivers.md", "architecture/database.md", "research/postcodes.md",
    "reviews/pr-12.md", "decisions/ADR-014.md", "progress/blocked.md", "issues/KUN-1.md",
    "sprints/sprint-1.md", "agent-rules/base.md", "somewhere-else.md",
]


def spec(**fields) -> AgentSpec:
    return AgentSpec(**({"handle": "security", "name": "Security reviewer", "instructions": "Look for risks."} | fields))


def test_builtins_keep_the_folder_matrix_and_issue_rules() -> None:
    policy = AgentPolicy()
    assert tuple(policy.specs) == BUILTIN_HANDLES
    for handle in BUILTIN_HANDLES:
        for path in PATHS:
            expected = permissions.access(handle, path)
            if handle == "reviewer" and expected is Access.WRITE:
                expected = Access.PROPOSE  # the reviewer has no document writes: read-only, as enforced today
            assert policy.access(handle, path) is expected, (handle, path)
        for issue_type in permissions.ISSUE_TYPES:
            assert policy.can_create_issue(handle, issue_type) == permissions.can_create_issue(handle, issue_type)
        assert policy.can_edit_issues(handle) == permissions.can_edit_issues(handle)


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"handle": "Security"}, "lower-case"),
        ({"handle": "sec-agent"}, "lower-case"),
        ({"tools": ["knowledge.read", "shell"]}, "Unknown tools: shell"),
        ({"access": {"agent-rules/*": "write"}}, "agent-rules"),
        ({"access": {"/etc/*": "write"}}, "relative"),
        ({"issue_types": ["story"]}, "issues.create"),
        ({"issue_types": ["saga"], "tools": ["issues.create"]}, "Unknown issue types"),
        ({"autonomy": {"deploy": "block"}}, "Unknown actions"),
    ],
)
def test_contracts_are_validated(fields: dict, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        spec(**fields)


def test_a_custom_agent_gets_exactly_its_contract() -> None:
    security = spec(
        tools=["knowledge.read", "knowledge.write", "board.read", "issues.create", "issues.comment"],
        access={"reviews/security/*": "write", "requirements/*": "propose"},
        issue_types=["bug"],
        autonomy={"issues.comment": "allow"},
    )
    policy = AgentPolicy([*builtin_specs(), security])
    assert policy.can_write("security", "reviews/security/2026-09.md")
    assert not policy.can_write("security", "reviews/other.md")
    assert policy.access("security", "requirements/checkout.md") is Access.PROPOSE
    assert policy.can_create_issue("security", "bug") and not policy.can_create_issue("security", "story")
    assert not policy.can_edit_issues("security")
    assert security.rule("issues.comment") == "allow" and security.rule("issues.create") == "ask"
    # Unknown agents may do nothing.
    assert not policy.can_write("marketing", "research/x.md")


def test_without_document_writes_an_agent_is_read_only_whatever_its_access_says() -> None:
    reader = spec(tools=["knowledge.read"], access={"reviews/*": "write"})
    assert reader.folder_access("reviews/r.md") is Access.PROPOSE
    assert not AgentPolicy([reader]).can_write("security", "reviews/r.md")


def test_agent_rules_stay_people_only() -> None:
    doc = builtin("documentation").model_copy(update={"access": {"*": Access.WRITE}})
    assert doc.folder_access("agent-rules/base.md") is Access.READ
    assert doc.folder_access("roadmap.md") is Access.WRITE


def test_role_for_custom_agent_names() -> None:
    assert role_for_agent_name("security-agent") == "security"
    assert role_for_agent_name("product-agent") == "product"
    assert role_for_agent_name(None) == "project-manager"


def test_autonomy_shapes_policy_and_writes() -> None:
    agent = spec(tools=["board.read", "issues.create", "issues.comment", "knowledge.write"],
                 issue_types=["bug"], autonomy={"issues.comment": "allow", "issues.create": "block"})
    policy = AgentPolicy([agent])
    assert policy.allowed("security", "issues.comment")
    assert not policy.allowed("security", "issues.create") and not policy.can_create_issue("security", "bug")
    writer = spec(tools=["knowledge.write", "issues.update"], autonomy={"knowledge.write": "allow", "issues.update": "allow"})
    assert writer.allows() == ["knowledge.write", "issues.update"]
    asking = writer.asking(["knowledge.write"])
    assert asking.allows() == ["issues.update"]

    blocked_writes = spec(tools=["knowledge.write"], access={"reviews/*": "write"}, autonomy={"knowledge.write": "block"})
    assert not AgentPolicy([blocked_writes]).can_write("security", "reviews/r.md")
    assert action_for("edit_file") == "knowledge.write" and action_for("checkpoint") is None


def test_an_agent_reports_stages_and_submits_a_result() -> None:
    results, stages = [], []
    reviewer = builtin("reviewer").model_copy(update={"output": "finding", "pipeline": "reviewer.commit"})
    st = stage_tool(reviewer.pipeline, lambda handle, name: stages.append((handle, name)))
    rt = result_tool(reviewer.output, lambda schema, items: results.append((schema, items)))
    assert asyncio.run(st.ainvoke({"current": "diff"})) == "ok"
    reply = asyncio.run(rt.ainvoke({"items": [{
        "severity": "high", "title": "Token in logs", "detail": "auth.py logs it", "refs": ["auth.py"],
    }]}))
    assert "Recorded 1 finding" in reply
    assert stages == [("reviewer.commit", "diff")]
    assert results == [("finding", [{"severity": "high", "title": "Token in logs", "detail": "auth.py logs it",
                                      "refs": ["auth.py"], "suggested_fix": ""}])]
    prompt = pipeline_instructions(reviewer.pipeline, can_steer=True) + result_instructions(reviewer.output)
    assert "1. **diff**: " in prompt and "2. **blast_radius**: " in prompt and "call `submit_result` once" in prompt


def test_output_and_pipeline_names_are_checked() -> None:
    with pytest.raises(ValidationError, match="Unknown output"):
        spec(output="essay")
    with pytest.raises(ValidationError, match="Unknown pipeline"):
        spec(pipeline="freestyle")


def test_plan_mode_denies_document_writes_even_when_contract_allows_them() -> None:
    original = builtin("project-manager")
    planned = planning_spec(original)
    assert planned.can("delegate") == original.can("delegate")
    assert planned.can("code.read") == original.can("code.read")
    assert not planned.can("knowledge.write")
    assert not planned.can("issues.create")
    assert not planned.can("graph.link")
    assert original.can("knowledge.write")
    assert not AgentPolicy([planned]).can_write("project-manager", "notes/x.md")
