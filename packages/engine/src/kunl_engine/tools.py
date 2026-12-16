"""Lightweight typed tool contracts backed by Pydantic and stdlib inspection."""
from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, get_args, get_origin, get_type_hints

from pydantic import BaseModel, ConfigDict, Field, create_model

InjectedToolCallId = object()


def _is_injected_call_id(annotation: Any) -> bool:
    if annotation is InjectedToolCallId:
        return True
    if get_origin(annotation) is Annotated:
        return any(meta is InjectedToolCallId for meta in get_args(annotation)[1:])
    return False


def _clean_description(name: str, func: Callable[..., Any], description: str | None) -> str:
    if description is not None:
        return description
    doc = inspect.getdoc(func)
    return doc if doc else name


def _build_args_schema(name: str, target: Callable[..., Any]) -> tuple[type[BaseModel], str | None]:
    sig = inspect.signature(target)
    try:
        hints = get_type_hints(target, include_extras=True)
    except Exception:
        hints = {}

    fields: dict[str, Any] = {}
    call_id_param: str | None = None
    for param_name, param in sig.parameters.items():
        if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        annotation = hints.get(param_name, param.annotation)
        if annotation is inspect.Parameter.empty:
            annotation = Any
        if _is_injected_call_id(annotation):
            call_id_param = param_name
            continue
        default = ... if param.default is inspect.Parameter.empty else param.default
        if get_origin(annotation) is Annotated:
            base, *meta = get_args(annotation)
            field_info = next((item for item in meta if hasattr(item, "default")), None)
            if field_info is not None:
                fields[param_name] = (base, field_info)
                continue
            annotation = base
        fields[param_name] = (annotation, Field(default=default) if default is not ... else ...)

    # FX hashes the wire schema when binding a journal. Keep the former
    # adapter's schema title and docstring so compatible runs can still resume.
    schema = create_model(name, __config__=ConfigDict(arbitrary_types_allowed=True),
                          __doc__=inspect.getdoc(target), **fields)
    return schema, call_id_param


def _injected_param(target: Callable[..., Any]) -> str | None:
    sig = inspect.signature(target)
    try:
        hints = get_type_hints(target, include_extras=True)
    except Exception:
        hints = {}
    for param_name, param in sig.parameters.items():
        annotation = hints.get(param_name, param.annotation)
        if _is_injected_call_id(annotation):
            return param_name
    return None


@dataclass(frozen=True)
class ToolDef:
    """Typed callable tool with a Pydantic schema and async invocation helper."""

    name: str
    description: str
    args_schema: type[BaseModel]
    func: Callable[..., Any] | None = None
    coroutine: Callable[..., Any] | None = None
    call_id_param: str | None = None

    @classmethod
    def from_function(
        cls,
        func: Callable[..., Any] | None = None,
        *,
        coroutine: Callable[..., Any] | None = None,
        name: str | None = None,
        description: str | None = None,
        args_schema: type[BaseModel] | None = None,
    ) -> ToolDef:
        target = coroutine or func
        if target is None:
            raise ValueError("ToolDef.from_function requires func or coroutine")
        if coroutine is None and inspect.iscoroutinefunction(func):
            coroutine = func
            func = None
        resolved_name = name or getattr(target, "__name__", "tool")
        resolved_desc = _clean_description(resolved_name, target, description)
        if args_schema is None:
            schema, call_id_param = _build_args_schema(resolved_name, target)
        else:
            schema = args_schema
            call_id_param = _injected_param(target)
        return cls(
            name=resolved_name,
            description=resolved_desc,
            args_schema=schema,
            func=func,
            coroutine=coroutine,
            call_id_param=call_id_param,
        )

    async def ainvoke(self, arguments: dict[str, Any] | None = None, *, call_id: str | None = None) -> Any:
        parsed = self.args_schema.model_validate(arguments or {})
        kwargs = {field_name: getattr(parsed, field_name) for field_name in type(parsed).model_fields}
        if self.call_id_param is not None:
            kwargs[self.call_id_param] = call_id
        if self.coroutine is not None:
            return await self.coroutine(**kwargs)
        assert self.func is not None
        result = self.func(**kwargs)
        if inspect.isawaitable(result):
            return await result
        return result


def tool(
    name_or_callable: str | Callable[..., Any] | None = None,
    *,
    args_schema: type[BaseModel] | None = None,
    description: str | None = None,
) -> Any:
    """Decorator turning a sync or async function into a `ToolDef`."""
    if callable(name_or_callable):
        return ToolDef.from_function(name_or_callable, args_schema=args_schema, description=description)

    tool_name = name_or_callable if isinstance(name_or_callable, str) else None

    def decorator(fn: Callable[..., Any]) -> ToolDef:
        return ToolDef.from_function(fn, name=tool_name, args_schema=args_schema, description=description)

    return decorator
