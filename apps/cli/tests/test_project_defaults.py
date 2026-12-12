"""Use the installed command surface; portable content must never execute or apply."""
import json

import httpx
import pytest
from typer.testing import CliRunner

from dotrix_cli.cli import app
from dotrix_cli.platform import PlatformClient
from dotrix_engine.project_defaults import FILENAME

cli = CliRunner()


def test_unlinked_preview_is_local_and_nonexecuting(tmp_path):
    marker = tmp_path / "must-not-exist"
    manifest = tmp_path / FILENAME
    proposal = {"model": "openai:gpt-5", "skills": ["repo-review"], "verification": [["touch", str(marker)]]}
    manifest.write_text(json.dumps({"version": 1, **proposal}))
    assert cli.invoke(app, ["config", "validate", str(manifest)]).exit_code == 0
    result = cli.invoke(app, ["config", "preview", "--project", str(tmp_path), "--json"])
    assert result.exit_code == 0, result.output
    snapshot = json.loads(result.output)
    assert snapshot["proposed_defaults"] == proposal
    assert snapshot["scope"] == "local_metadata_only"
    assert snapshot["effective_nova_defaults"] is None and snapshot["applied"] is False
    assert not marker.exists()
    assert not (tmp_path / ".dotrix").exists()


@pytest.mark.parametrize("raw", [
    '{"version":1,"permissions":{"all":"allow"}}',
    '{"version":1,"api_key":"secret-value"}',
    '{"version":1,"providers":{}}',
    '{"version":1,"plugins":[]}',
    '{"version":1,"network":[]}',
    '{"version":1,"model":"openai/gpt-5"}',
    '{"version":1,"verification":["pnpm test"]}',
    '{"version":1,"skills":["https://not-a-skill.example"]}',
    '{"version":1,"skills":["same","same"]}',
    '{"version":1,"version":2}',
    '{"version":true}',
    '{"version":2}',
    '{"version":1,"verification":[["test\\ncommand"]]}',
    " " * 16_385,
])
def test_validation_rejects_scope_escalation_and_invalid_documents(tmp_path, raw):
    file = tmp_path / FILENAME
    file.write_text(raw)
    result = cli.invoke(app, ["config", "validate", str(file)])
    assert result.exit_code == 1, result.output
    assert "secret-value" not in result.output


def test_schema_and_linked_config_provenance(tmp_path, linked_repo, monkeypatch):
    calls = []
    active = {"model": {"value": "anthropic:active", "source": "personal_default"}, "project_model": "openai:project"}

    def mock(request):
        calls.append((request.method, request.url.path))
        return httpx.Response(200, json=active)

    def client(*args, **kwargs):
        http = httpx.Client(base_url="http://fake", transport=httpx.MockTransport(mock))
        return PlatformClient("http://fake", http=http)

    monkeypatch.setattr(PlatformClient, "signed_in", client)
    (linked_repo / FILENAME).write_text('{"version":1,"model":"openai:proposal"}')
    schema = cli.invoke(app, ["config", "schema"])
    assert schema.exit_code == 0 and json.loads(schema.output)["additionalProperties"] is False
    shown = cli.invoke(app, ["config", "show", "-p", str(linked_repo), "--json"])
    assert shown.exit_code == 0, shown.output
    assert json.loads(shown.output)["effective_nova_defaults"] == active
    assert "openai:proposal" not in shown.output
    preview = cli.invoke(app, ["config", "preview", "-p", str(linked_repo), "--json"])
    assert preview.exit_code == 0, preview.output
    result = json.loads(preview.output)
    assert result["effective_nova_defaults"] == active
    assert result["proposed_defaults"] == {"model": "openai:proposal"}
    assert result["applied"] is False
    assert len(calls) == 2 and all(m == "GET" and path.endswith("/agent/chat-defaults") for m, path in calls)
    offline = cli.invoke(app, ["config", "show", "-p", str(linked_repo), "--offline", "--json"])
    assert offline.exit_code == 0 and json.loads(offline.output)["effective_nova_defaults"] is None
    assert len(calls) == 2
