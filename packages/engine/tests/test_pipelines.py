"""Pipelines: stage guidance, the defaults, and the checkpoint tool contract."""
import asyncio

from dotrix_engine.builtins import builtin_specs
from dotrix_engine.outputs import SCHEMAS
from dotrix_engine.pipelines import DEFAULTS, MODES, PIPELINES, checkpoint_tool, instructions


def test_every_pipeline_is_well_formed() -> None:
    for pipeline in PIPELINES.values():
        names = pipeline.stage_names
        assert len(names) == len(set(names)) and all(s.guidance for s in pipeline.stages), pipeline.name
        assert pipeline.output is None or pipeline.output in SCHEMAS
    assert set(MODES) <= set(PIPELINES)


def test_built_ins_follow_their_default_pipelines() -> None:
    for spec in builtin_specs():
        assert spec.pipeline == DEFAULTS[spec.handle]
        expected = PIPELINES[spec.pipeline].output if spec.handle != "project-manager" else None
        assert spec.output == expected


def test_the_checkpoint_line_only_when_the_agent_can_steer() -> None:
    assert "call `checkpoint`" in instructions("pm.request", can_steer=True)
    assert "checkpoint" not in instructions("pm.request", can_steer=False)
    assert "call `checkpoint`" not in instructions("pm.triage", can_steer=True)  # no checkpoint stage


def test_checkpoint_tool_contract() -> None:
    tool = checkpoint_tool()
    assert tool.name == "checkpoint"
    assert set(tool.args_schema.model_fields) == {"summary", "plan"}
    assert asyncio.run(tool.ainvoke({"summary": "Big job", "plan": ["Spec", "Impact"]})) == (
        "The person said to go ahead with the plan."
    )
