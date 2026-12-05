import pytest

from dotrix_backend.modules.intelligence.agents.fx_pilot import _connection
from dotrix_backend.modules.intelligence.agents.llm import (
    ModelUnavailable,
    limit_error,
    limit_resets_in,
)


@pytest.mark.parametrize("provider", ["anthropic", "openai", "google_genai", "nvidia"])
def test_fx_provider_connection_requires_its_own_key(provider):
    model = f"{provider}:test"
    with pytest.raises(ModelUnavailable, match="No personal key"):
        _connection(model, {"other-provider": "wrong"})
    connection = _connection(model, {provider: "scripted-key"})
    assert connection.model == "test"
    assert connection.api_key == "scripted-key"
    assert connection.base_url.startswith("https://")


def test_e2e_models_cannot_run_without_the_flag():
    with pytest.raises(ModelUnavailable, match="DOTRIX_E2E_MODELS"):
        _connection("e2e:rules", {})


def test_backend_recognizes_provider_limits_without_graph_exceptions():
    error = RuntimeError("Provider rate limit; try again in 25s")
    assert limit_error(error) and limit_resets_in(error) == 25
    assert limit_error(RuntimeError("service unavailable")) is None
