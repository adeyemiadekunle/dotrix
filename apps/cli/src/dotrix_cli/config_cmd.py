"""Validate portable project defaults and inspect live settings without applying them."""
from __future__ import annotations

import json
from pathlib import Path

import typer

from dotrix_engine.config import ProjectConfig
from dotrix_engine.project_defaults import FILENAME, ProjectDefaults, load_project_defaults

from .platform import PlatformClient, PlatformError
from .sync import LinkState

config_app = typer.Typer(help="Inspect effective settings and preview portable project defaults.", no_args_is_help=True)


def _emit(data: dict, as_json: bool) -> None:
    if as_json:
        typer.echo(json.dumps(data, indent=2, ensure_ascii=True))
    else:
        for key, value in data.items():
            label = key.replace("_", " ").capitalize()
            if isinstance(value, dict):
                typer.echo(f"{label}:")
                for name, item in value.items():
                    typer.echo(f"  {name}: {json.dumps(item, ensure_ascii=True)}")
            else:
                typer.echo(f"{label}: {json.dumps(value, ensure_ascii=True)}")


def _fail(exc: Exception) -> None:
    typer.echo(str(exc), err=True)
    raise typer.Exit(1)


def _read_settings(root: Path, offline: bool) -> dict:
    config_dir = root / ".dotrix"
    local_file = config_dir / "config.yaml"
    local_model = ProjectConfig.load(str(root)).model if local_file.is_file() else None
    linked = LinkState.load(config_dir)
    if linked is None or offline:
        # A local mirror is not evidence of the live server defaults.
        return {
            "scope": "local_metadata_only",
            "effective_nova_defaults": None,
            "local_project_model": {"value": local_model, "source": ".dotrix/config.yaml"} if local_model else None,
        }
    client = PlatformClient.signed_in(linked.api_url)
    try:
        defaults = client.get(f"/workspaces/{linked.workspace_id}/projects/{linked.project_id}/agent/chat-defaults")
    finally:
        client.http.close()
    return {
        "scope": "new_nova_chat_without_an_explicit_model",
        "effective_nova_defaults": defaults,
        "local_project_model": {"value": local_model, "source": ".dotrix/config.yaml"} if local_model else None,
    }


@config_app.command()
def schema() -> None:
    """Print the JSON Schema for editor validation."""
    _emit(ProjectDefaults.model_json_schema(), as_json=True)


@config_app.command()
def validate(file: Path = typer.Argument(Path(FILENAME))) -> None:
    """Validate one defaults file locally. Does not contact Dotrix."""
    try:
        load_project_defaults(file)
    except (OSError, ValueError) as exc:
        _fail(exc)
    typer.echo("Project defaults are valid.")


@config_app.command()
def show(
    project: Path = typer.Option(Path("."), "--project", "-p", help="Root of the Dotrix checkout."),
    offline: bool = typer.Option(False, "--offline", help="Only show local metadata, not live defaults."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON."),
) -> None:
    """Show the source of defaults for a fresh Nova chat; never read a repository defaults file."""
    try:
        _emit(_read_settings(project, offline), as_json)
    except (OSError, ValueError, TypeError, PlatformError) as exc:
        _fail(exc)


@config_app.command()
def preview(
    file: Path | None = typer.Argument(None, help="Project defaults file (defaults to dotrix.project.json)."),
    project: Path = typer.Option(Path("."), "--project", "-p", help="Root of the Dotrix checkout."),
    offline: bool = typer.Option(False, "--offline", help="Only compare with local metadata."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON."),
) -> None:
    """Preview suggestions beside current settings. Never imports, runs or enables them."""
    try:
        proposed = load_project_defaults(file or project / FILENAME)
        settings = _read_settings(project, offline)
        _emit({
            **settings, "proposed_defaults": proposed.proposals(),
            "proposal_source": FILENAME if file is None else file.name, "applied": False,
        }, as_json)
    except (OSError, ValueError, TypeError, PlatformError) as exc:
        _fail(exc)
