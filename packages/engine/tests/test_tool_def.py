from __future__ import annotations

from typing import Annotated

import pytest
from pydantic import BaseModel, ValidationError

from dotrix_engine.tools import InjectedToolCallId, ToolDef, tool


class Args(BaseModel):
    count: int


@pytest.mark.parametrize("explicit_schema", [False, True])
async def test_tool_def_validates_args_and_keeps_runtime_call_identity_out_of_schema(explicit_schema):
    @tool("count_items", args_schema=Args if explicit_schema else None)
    async def count_items(count: int, call_id: Annotated[str | None, InjectedToolCallId] = None):
        """Count the requested items."""
        return count, call_id

    assert isinstance(count_items, ToolDef)
    assert count_items.name == "count_items"
    assert set(count_items.args_schema.model_json_schema()["properties"]) == {"count"}
    assert await count_items.ainvoke({"count": "2", "call_id": "ignored"}, call_id="actual-call") == (2, "actual-call")
    with pytest.raises(ValidationError):
        await count_items.ainvoke({"count": "invalid"})
