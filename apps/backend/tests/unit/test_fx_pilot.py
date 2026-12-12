"""The fx pilot uses fixed providers and the requesting person's credentials."""
import pytest

from dotrix_backend.modules.intelligence.agents.fx_pilot import _connection
from dotrix_backend.modules.intelligence.agents.llm import ModelUnavailable


def test_fx_pilot_resolves_a_fixed_openai_endpoint_without_exposing_the_key():
    connection = _connection("openai:example-model", {"openai": "private-test-key"})
    assert connection.model == "example-model"
    assert connection.base_url == "https://api.openai.com/v1"
    assert connection.api_key == "private-test-key"
    assert "private-test-key" not in repr(connection)


def test_fx_pilot_reaches_anthropic_and_google_through_openai_compatible_endpoints():
    anthropic = _connection("anthropic:claude-haiku-5-5", {"anthropic": "private-test-key"})
    assert (anthropic.model, anthropic.base_url) == ("claude-haiku-5-5", "https://api.anthropic.com/v1")
    gemini = _connection("google_genai:gemini-3.8-flash", {"google_genai": "private-google-key"})
    assert (gemini.model, gemini.base_url) == (
        "gemini-3.8-flash",
        "https://generativelanguage.googleapis.com/v1beta/openai",
    )


@pytest.mark.parametrize("model,keys", [
    ("openai:example-model", {"anthropic": "other-provider-key"}),
    ("google_genai:example-model", {"openai": "other-provider-key"}),
    ("custom:example-model", {"custom": "personal-key"}),
    ("https://example.test/v1:model", {"https": "personal-key"}),
])
def test_fx_pilot_rejects_missing_keys_or_unapproved_provider_endpoints(model, keys):
    with pytest.raises(ModelUnavailable):
        _connection(model, keys)


def test_fx_pilot_e2e_model_requires_flag_and_decides_deterministically():
    from dotrix_backend.modules.intelligence.agents.e2e_fx import decide_e2e_response

    with pytest.raises(ModelUnavailable, match="DOTRIX_E2E_MODELS=true"):
        _connection("e2e:rules", {}, e2e_models=False)

    conn = _connection("e2e:rules", {}, e2e_models=True)
    assert conn.model == "rules" and conn.base_url.startswith("http://127.0.0.1:")
    assert conn.digest_url == "https://e2e.dotrix.invalid/rules"

    assert decide_e2e_response({"messages": [{"role": "user", "content": "Hello Nova"}]}) == (
        "text",
        "Test model reply: Hello Nova",
    )
    assert decide_e2e_response({"messages": [{"role": "user", "content": "Create issue: Dark mode"}]}) == (
        "call",
        "create_issue",
        {"type": "task", "title": "Dark mode", "priority": "medium"},
    )
    assert decide_e2e_response({"messages": [{"role": "user", "content": "Plan: Spec; Ship"}]}) == (
        "call",
        "checkpoint",
        {"summary": "A plan for this request", "plan": ["Spec", "Ship"]},
    )
    assert decide_e2e_response({"messages": [{"role": "user", "content": "Save plan: Auth; Add login; Test"}]})[1] == (
        "save_plan"
    )
    assert decide_e2e_response({"messages": [{"role": "user", "content": "Research: UK VAT"}]}) == (
        "call",
        "web_search",
        {"query": "UK VAT"},
    )
    delegated = decide_e2e_response({
        "tools": [{"type": "function", "function": {"name": "delegate_tasks"}}],
        "messages": [{"role": "user", "content": "Please involve research.\n\nWho ships this?"}],
    })
    assert delegated == (
        "call",
        "delegate_tasks",
        {"tasks": [{"key": "research", "agent": "research", "brief": "Who ships this?", "expected_result": "Findings"}]},
    )
    assert decide_e2e_response({
        "messages": [
            {"role": "assistant", "tool_calls": [{"id": "c1", "function": {"name": "web_search"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "See https://example.test/vat for details."},
        ]
    }) == ("call", "fetch_page", {"url": "https://example.test/vat"})
    assert decide_e2e_response({
        "messages": [
            {"role": "assistant", "tool_calls": [{"id": "c2", "function": {"name": "fetch_page"}}]},
            {"role": "tool", "tool_call_id": "c2", "content": "[S1] <web_content>The standard VAT rate is twenty percent.</web_content>"},
        ]
    })[1] == "submit_result"


def test_fx_bindings_name_the_pinned_artifact_and_keep_todays_upgrades():
    from dotrix_backend.modules.intelligence.agents import fx_pilot

    assert fx_pilot._VERSION == f"libfx-{fx_pilot._LIBFX}-chat-3"
    assert fx_pilot._DURABLE_VERSION == f"libfx-{fx_pilot._LIBFX}-delegation-3"
    assert fx_pilot._earlier_bindings("0.0.16") == {
        "libfx-0.0.15-pilot-1": True, "libfx-0.0.15-delegation-1": True,
        "libfx-0.0.16-pilot-2": False, "libfx-0.0.16-delegation-2": False,
    }


def test_the_kai_runtime_resumes_bindings_made_on_fx_0_0_16():
    from dotrix_backend.modules.intelligence.agents import fx_pilot

    assert fx_pilot._earlier_bindings("0.0.17-kai.1") == {
        "libfx-0.0.15-pilot-1": True, "libfx-0.0.15-delegation-1": True,
        "libfx-0.0.16-pilot-2": False, "libfx-0.0.16-delegation-2": False,
        "libfx-0.0.16-chat-3": False, "libfx-0.0.16-delegation-3": False,
    }


def test_kai_2_resumes_bindings_made_on_kai_1_and_on_fx_0_0_16():
    from dotrix_backend.modules.intelligence.agents import fx_pilot

    assert fx_pilot._earlier_bindings("0.0.17-kai.2") == {
        "libfx-0.0.15-pilot-1": True, "libfx-0.0.15-delegation-1": True,
        "libfx-0.0.16-pilot-2": False, "libfx-0.0.16-delegation-2": False,
        "libfx-0.0.16-chat-3": False, "libfx-0.0.16-delegation-3": False,
        "libfx-0.0.17-kai.1-chat-3": False, "libfx-0.0.17-kai.1-delegation-3": False,
    }


def test_kai_3_resumes_bindings_made_on_kai_2_kai_1_and_on_fx_0_0_16():
    from dotrix_backend.modules.intelligence.agents import fx_pilot

    assert fx_pilot._earlier_bindings("0.0.17-kai.3") == {
        "libfx-0.0.15-pilot-1": True, "libfx-0.0.15-delegation-1": True,
        "libfx-0.0.16-pilot-2": False, "libfx-0.0.16-delegation-2": False,
        "libfx-0.0.16-chat-3": False, "libfx-0.0.16-delegation-3": False,
        "libfx-0.0.17-kai.1-chat-3": False, "libfx-0.0.17-kai.1-delegation-3": False,
        "libfx-0.0.17-kai.2-chat-3": False, "libfx-0.0.17-kai.2-delegation-3": False,
    }


def test_0_0_18_kai_1_resumes_bindings_made_on_every_0_0_17_kai_and_on_fx_0_0_16():
    from dotrix_backend.modules.intelligence.agents import fx_pilot

    assert fx_pilot._earlier_bindings("0.0.18-kai.1") == {
        "libfx-0.0.15-pilot-1": True, "libfx-0.0.15-delegation-1": True,
        "libfx-0.0.16-pilot-2": False, "libfx-0.0.16-delegation-2": False,
        "libfx-0.0.16-chat-3": False, "libfx-0.0.16-delegation-3": False,
        "libfx-0.0.17-kai.1-chat-3": False, "libfx-0.0.17-kai.1-delegation-3": False,
        "libfx-0.0.17-kai.2-chat-3": False, "libfx-0.0.17-kai.2-delegation-3": False,
        "libfx-0.0.17-kai.3-chat-3": False, "libfx-0.0.17-kai.3-delegation-3": False,
    }


def test_0_0_18_kai_2_resumes_bindings_made_on_0_0_18_kai_1_every_0_0_17_kai_and_on_fx_0_0_16():
    from dotrix_backend.modules.intelligence.agents import fx_pilot

    assert fx_pilot._earlier_bindings("0.0.18-kai.2") == {
        "libfx-0.0.15-pilot-1": True, "libfx-0.0.15-delegation-1": True,
        "libfx-0.0.16-pilot-2": False, "libfx-0.0.16-delegation-2": False,
        "libfx-0.0.16-chat-3": False, "libfx-0.0.16-delegation-3": False,
        "libfx-0.0.17-kai.1-chat-3": False, "libfx-0.0.17-kai.1-delegation-3": False,
        "libfx-0.0.17-kai.2-chat-3": False, "libfx-0.0.17-kai.2-delegation-3": False,
        "libfx-0.0.17-kai.3-chat-3": False, "libfx-0.0.17-kai.3-delegation-3": False,
        "libfx-0.0.18-kai.1-chat-3": False, "libfx-0.0.18-kai.1-delegation-3": False,
    }


def test_0_0_19_kai_1_resumes_bindings_made_on_0_0_18_kai_2_and_earlier():
    from dotrix_backend.modules.intelligence.agents import fx_pilot

    assert fx_pilot._earlier_bindings("0.0.19-kai.1") == {
        "libfx-0.0.15-pilot-1": True, "libfx-0.0.15-delegation-1": True,
        "libfx-0.0.16-pilot-2": False, "libfx-0.0.16-delegation-2": False,
        "libfx-0.0.16-chat-3": False, "libfx-0.0.16-delegation-3": False,
        "libfx-0.0.17-kai.1-chat-3": False, "libfx-0.0.17-kai.1-delegation-3": False,
        "libfx-0.0.17-kai.2-chat-3": False, "libfx-0.0.17-kai.2-delegation-3": False,
        "libfx-0.0.17-kai.3-chat-3": False, "libfx-0.0.17-kai.3-delegation-3": False,
        "libfx-0.0.18-kai.1-chat-3": False, "libfx-0.0.18-kai.1-delegation-3": False,
        "libfx-0.0.18-kai.2-chat-3": False, "libfx-0.0.18-kai.2-delegation-3": False,
    }


def test_a_later_artifact_upgrades_only_the_bindings_it_was_shown_to_resume(monkeypatch):
    from dotrix_backend.modules.intelligence.agents import fx_pilot
    from dotrix_engine.runtimes import fx as fx_module

    monkeypatch.setitem(fx_module.LIBFX_ARTIFACTS, "0.0.17-test", ("0.0.16",))
    monkeypatch.setitem(fx_module.LIBFX_ARTIFACTS, "0.0.18-test", ())
    later = fx_pilot._earlier_bindings("0.0.17-test")
    assert later["libfx-0.0.16-chat-3"] is False and later["libfx-0.0.16-delegation-3"] is False
    assert later["libfx-0.0.16-pilot-2"] is False and later["libfx-0.0.15-pilot-1"] is True
    assert "libfx-0.0.17-test-chat-3" not in later  # its own version is current, not earlier
    # Without 0.0.16 in its list, a 0.0.16 binding is not upgraded: it fails closed for a compatible reader.
    assert not any(name.startswith("libfx-0.0.16") for name in fx_pilot._earlier_bindings("0.0.18-test"))


@pytest.mark.parametrize("model,keys,e2e,expected", [
    ("openai:gpt-5", {"openai": "key"}, False, True),
    ("anthropic:claude-haiku-5-5", {"anthropic": "key"}, False, True),
    ("nvidia:llama-3.3-70b", {"nvidia": "nvapi-key"}, False, True),
    ("google_genai:gemini-3.8-flash", {"google_genai": "key"}, False, True),
    ("e2e:rules", {}, True, True),
    ("e2e:rules", {}, False, False),
    ("openai:gpt-5", {"anthropic": "key"}, False, False),
    ("openai:", {"openai": "key"}, False, False),
    (None, {"openai": "key"}, False, False),
])
def test_fx_supports_model_checks_provider_and_key(model, keys, e2e, expected):
    from dotrix_backend.modules.intelligence.agents.fx_pilot import fx_supports_model

    assert fx_supports_model(model, keys, e2e_models=e2e) is expected


def test_fx_change_tools_allows_non_pm_specialist_and_rejects_mismatch():
    import uuid

    from dotrix_backend.core.crypto import Secrets
    from dotrix_backend.modules.intelligence.agents.fx_tools import fx_change_tools
    from dotrix_backend.modules.intelligence.agents.runtime_tools import RuntimeRunScope
    from dotrix_backend.modules.intelligence.agents.unattended import Unattended
    from dotrix_engine.builtins import builtin
    from dotrix_engine.contracts import AgentPolicy

    docs = builtin("documentation")
    product = builtin("product")
    policy = AgentPolicy([docs, product])
    unattended = Unattended(policy, {}, {}, 0)
    scope = RuntimeRunScope(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), "documentation", 1, "sess-1")

    async def noop():
        return None

    tools = fx_change_tools(None, Secrets(None), scope=scope, spec=docs, policy=policy,  # type: ignore[arg-type]
                            unattended=unattended, work_mode=None, mode_context=None, authorize=noop)
    names = {t.name for t in tools}
    assert {"write_file", "edit_file"} <= names

    with pytest.raises(ValueError, match="admitted run"):
        fx_change_tools(None, Secrets(None), scope=scope, spec=product, policy=policy,  # type: ignore[arg-type]
                        unattended=unattended, work_mode=None, mode_context=None, authorize=noop)
