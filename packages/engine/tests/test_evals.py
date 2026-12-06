"""Structural evals: saved cases per agent (tests/evals/*.yaml) checked against contracts and tools."""
import asyncio
import inspect
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from dotrix_engine.builtins import builtin_specs, introduce, role_instructions
from dotrix_engine.catalog import action_for, group, tool_name
from dotrix_engine.contracts import PM_HANDLE, AgentPolicy
from dotrix_engine.outputs import PIPELINES as OUTPUT_PIPELINES
from dotrix_engine.outputs import result_instructions, result_tool, stage_tool
from dotrix_engine.pipelines import PIPELINES, checkpoint_tool
from dotrix_engine.pipelines import instructions as pipeline_instructions
from dotrix_engine.prompts import LEAD_GUIDE
from dotrix_engine.web import WEB_GUIDE, FakeSearch, PageFetcher, SearchHit, build_web_tools

CASES = [
    pytest.param(case, id=f"{path.stem}: {case['name']}")
    for path in sorted((Path(__file__).parent / "evals").glob("*.yaml"))
    for case in yaml.safe_load(path.read_text(encoding="utf-8"))
]

_PAGE = "<html><head><title>VAT rates</title></head><body><p>" + "The standard rate of VAT is 20%. " * 20 + "</p></body></html>"


def _web() -> list:
    async def public(host: str, port: int) -> list[str]:
        return ["93.184.215.14"]

    def site(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=_PAGE.encode(), headers={"content-type": "text/html"})

    fetcher = PageFetcher(resolver=public, transport=httpx.MockTransport(site), min_interval=0, respect_robots=False)
    search = FakeSearch(default=[SearchHit("https://www.gov.uk/vat", "VAT rates", "The standard rate is 20%")])
    return build_web_tools(search=search, fetcher=fetcher)


async def _call(fn: Any, args: dict[str, Any]) -> str:
    from pydantic import ValidationError

    try:
        if hasattr(fn, "ainvoke"):
            out = await fn.ainvoke(args)
        elif inspect.iscoroutinefunction(fn):
            out = await fn(**args)
        else:
            out = fn(**args)
    except ValidationError as exc:
        return f"Error: {exc}"
    return out if isinstance(out, str) else str(out)


@pytest.mark.parametrize("case", CASES)
def test_eval(case: dict[str, Any]) -> None:
    agents = builtin_specs()
    if "overrides" in case:
        agents = [spec.model_copy(update=case["overrides"]) if spec.handle == case["agent"] else spec for spec in agents]
    policy = AgentPolicy(agents)
    spec = policy.spec(case["agent"])
    mode = case.get("mode")
    pipeline_name = mode or spec.pipeline
    output_name = PIPELINES[mode].output if mode else spec.output

    offered: set[str] = set()
    for group_id in spec.tools:
        if not spec.can(group_id):
            continue
        if group_id == "delegate":
            offered.add("delegate_tasks")
        elif group_id == "web.search" and not case.get("web"):
            offered.add("web_search")
        else:
            offered.update(group(group_id).names)

    results: list = []
    tools_by_name: dict[str, Any] = {}
    if pipeline_name and pipeline_name in OUTPUT_PIPELINES:
        st = stage_tool(pipeline_name, lambda _p, _s: None)
        tools_by_name["stage"] = st
        offered.add("stage")
        if PIPELINES[pipeline_name].steers:
            tools_by_name["checkpoint"] = checkpoint_tool()
            offered.add("checkpoint")
    if output_name:
        rt = result_tool(output_name, lambda _schema, items: results.extend(items))
        tools_by_name["submit_result"] = rt
        offered.add("submit_result")
    if case.get("web") and spec.can("web.search"):
        for wtool in _web():
            tools_by_name[tool_name(wtool)] = wtool

    parts = [f"{introduce(spec, 'Kunemi')}\n\n{role_instructions(spec)}"]
    if spec.handle != PM_HANDLE:
        parts.append(LEAD_GUIDE)
    if spec.can("delegate"):
        parts.append("## Delegating")
    if pipeline_name and pipeline_name in PIPELINES:
        parts.append(pipeline_instructions(pipeline_name, can_steer=True))
    if output_name:
        parts.append(result_instructions(output_name))
    if case.get("web") and spec.can("web.search"):
        parts.append(WEB_GUIDE)
    system = "\n\n".join(parts)

    pending: list[str] = []
    tool_messages: list[str] = []
    denied = False
    for step in case["script"]:
        if "tool" not in step:
            continue
        name = step["tool"]
        args = dict(step.get("args") or {})
        if name in ("write_file", "edit_file") and not spec.can("knowledge.write"):
            denied = True
            tool_messages.append(f"Permission denied: {spec.handle} has no document writes")
            continue
        action = action_for(name)
        if name == "checkpoint" or (action is not None and spec.rule(action) != "allow"):
            pending.append(name)
            break
        if name in tools_by_name:
            tool_messages.append(asyncio.run(_call(tools_by_name[name], args)))

    expect = case.get("expect", {})
    for name in expect.get("tools_include", []):
        assert name in offered, f"{name} not offered: {sorted(offered)}"
    for name in expect.get("tools_exclude", []):
        assert name not in offered, f"{name} offered"
    if "pending" in expect:
        assert pending == expect["pending"]
    if expect.get("denied"):
        assert denied
    for text in expect.get("tool_contains", []):
        assert any(text in m for m in tool_messages), (text, tool_messages)
    if "tool_errors" in expect:
        assert sum(m.startswith("Error") for m in tool_messages) == expect["tool_errors"], tool_messages
    if "results" in expect:
        assert len(results) == expect["results"]
    for text in expect.get("prompt_contains", []):
        assert text in system, text
    for text in expect.get("prompt_excludes", []):
        assert text not in system, text
