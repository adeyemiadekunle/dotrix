import pytest

from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.intelligence.agents.llm import (
    GeminiWithBuiltinTools,
    ModelUnavailable,
    build_chat_model,
    is_platform_model_factory,
    settings_model_factory,
)
from dotrix_backend.modules.workspace.projects.models import Project


def search_files(query: str) -> str:
    """Stand-in function tool."""
    return query


@pytest.mark.parametrize(("provider", "endpoint", "model"), [
    ("xai", "https://api.x.ai/v1", "grok-4.7"),
    ("deepseek", "https://api.deepseek.com/v1", "deepseek-flash"),
    ("mistral", "https://api.mistral.ai/v1", "mistral-small-latest"),
    ("groq", "https://api.groq.com/openai/v1", "openai/gpt-oss-120b"),
    ("openrouter", "https://openrouter.ai/api/v1", "openai/gpt-5.5"),
    ("nvidia", "https://integrate.api.nvidia.com/v1", "nvidia/nemotron-3-ultra-550b-a55b"),
])
def test_compatible_providers_use_their_fixed_endpoint(provider: str, endpoint: str, model: str) -> None:
    chat = build_chat_model(f"{provider}:{model}", "test-provider-key")
    assert chat.model_name == model and str(chat.openai_api_base) == endpoint
    assert chat.openai_api_key.get_secret_value() == "test-provider-key"



def test_nvidia_asks_for_usage_while_streaming_so_a_run_s_tokens_are_counted() -> None:
    # Off a custom endpoint ChatOpenAI leaves stream usage off, and a DeepAgents run on NVIDIA recorded 0 tokens.
    assert build_chat_model("nvidia:nvidia/nemotron-3-ultra-550b-a55b", "k").stream_usage is True
    assert build_chat_model("mistral:mistral-small-latest", "k").stream_usage is None  # not checked yet

def test_anthropic_and_openai_ignore_a_base_url_in_the_servers_environment(monkeypatch) -> None:
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://elsewhere.example")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://elsewhere.example")
    assert build_chat_model("anthropic:claude-haiku-5-5", "k").anthropic_api_url == "https://api.anthropic.com"
    assert str(build_chat_model("openai:gpt-5.5", "k").openai_api_base) == "https://api.openai.com/v1"


def test_gemini_enables_builtin_tools_alongside_function_calling() -> None:
    model = build_chat_model("google_genai:gemini-3.8-flash", "test-key")
    assert isinstance(model, GeminiWithBuiltinTools)
    bound = model.bind_tools([search_files, {"google_search": {}}])
    config = bound.kwargs["tool_config"]
    enabled = config["include_server_side_tool_invocations"] if isinstance(config, dict) else (
        config.include_server_side_tool_invocations
    )
    assert enabled is True


def settings(**keys: str) -> Settings:
    return Settings(
        database_url="postgresql+asyncpg://localhost/unused",
        jwt_secret="test-only-jwt-secret-not-used-anywhere-else",  # type: ignore[arg-type]
        anthropic_api_key=keys.get("anthropic"),  # type: ignore[arg-type]
        google_api_key=keys.get("google"),  # type: ignore[arg-type]
        openai_api_key=None,
    )


@pytest.mark.parametrize("key", [None, "", "   "])
def test_missing_or_empty_key_is_model_unavailable(key: str | None) -> None:
    factory = settings_model_factory(settings(google=key) if key is not None else settings())
    with pytest.raises(ModelUnavailable):
        factory(Project(model="google_genai:gemini-3.8-flash"))


def test_factory_builds_the_projects_model() -> None:
    choice = settings_model_factory(settings())(Project(model="google_genai:gemini-3.8-flash"), keys={"google_genai": "test-key"})
    assert isinstance(choice.model, GeminiWithBuiltinTools)
    assert choice.web_search == {"google_search": {}}


@pytest.mark.parametrize("model", [
    "xai:grok-4.7", "deepseek:deepseek-flash", "mistral:mistral-small-latest", "groq:openai/gpt-oss-120b",
    "openrouter:openai/gpt-5.5", "nvidia:nvidia/nemotron-3-ultra-550b-a55b",
])
def test_providers_without_a_built_in_web_search_still_run(model: str) -> None:
    """A conversation on them used to fail before its first model call (no native search to give)."""
    choice = settings_model_factory(settings())(Project(model=model), keys={model.partition(":")[0]: "test-key"})
    assert choice.model.model_name == model.partition(":")[2] and choice.web_search is None


def test_e2e_models_need_the_flag_and_never_run_in_production() -> None:
    project = Project(model="e2e:rules")
    with pytest.raises(ModelUnavailable):
        settings_model_factory(settings())(project)
    enabled = settings().model_copy(update={"e2e_models": True})
    assert settings_model_factory(enabled)(project).web_search is None
    with pytest.raises(ValueError, match="e2e_models"):
        Settings(
            database_url="postgresql+asyncpg://localhost/unused",
            jwt_secret="test-only-jwt-secret-not-used-anywhere-else",  # type: ignore[arg-type]
            env="production",
            email_backend="sendly",
            DOTRIX_SENDLY_API_KEY="sk_test_not_a_real_key",
            e2e_models=True,
        )


def test_is_platform_model_factory_distinguishes_production_factory_from_test_stubs() -> None:
    from types import SimpleNamespace

    class _Stub:
        def factory(self, *_args, **_kwargs):
            return None

    def plain(*_args, **_kwargs):
        return None

    assert is_platform_model_factory(SimpleNamespace(model_factory=settings_model_factory(settings()))) is True
    assert is_platform_model_factory(SimpleNamespace(model_factory=None)) is False
    assert is_platform_model_factory(SimpleNamespace()) is False
    assert is_platform_model_factory(SimpleNamespace(model_factory=lambda *_a, **_k: None)) is False
    assert is_platform_model_factory(SimpleNamespace(model_factory=plain)) is False
    assert is_platform_model_factory(SimpleNamespace(model_factory=_Stub().factory)) is False
