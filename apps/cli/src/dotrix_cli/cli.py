"""CLI front-end for the PM Agent System.

Intentionally thin: config / ingest / tasks / ics / approvals / agent contain
all the logic and know nothing about terminals. A later desktop app imports
those same modules and swaps out typer.prompt/echo + the interrupt loop below
for native UI.

Task commands (`task ...`, `next`) are direct board operations, NOT agent
calls, so they don't pass through the Action Mode gate. That's deliberate:
they're how humans and coding agents (Claude Code, Codex) move work along.
The gate exists to stop the *PM agent* from writing without being asked.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import typer
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver

from dotrix_engine import approvals, registry
from dotrix_engine import tasks as T
from dotrix_engine.agent import build_agent
from dotrix_engine.config import ProjectConfig, scaffold
from dotrix_engine.gitguard import protect as git_protect
from dotrix_engine.handoff import install_handoff
from dotrix_engine.ics import export_calendar
from dotrix_engine.ingest import ingest_doc
from dotrix_engine.jobs import get_job, list_jobs, resume_job, start_job

from . import repo as repo_facts
from .agent_client import (
    APPROVAL_MODES,
    RUNTIMES,
    WORK_MODES,
    ApprovalNotAllowed,
    Outcome,
    PlatformAgent,
)
from .board import CODING_AGENTS, PlatformBoard
from .codes import CODING_STATUS, codes_app
from .platform import (
    CLIENT_NAME,
    KeychainUnavailable,
    KeyringStore,
    PlatformClient,
    PlatformError,
    api_url,
    device_login,
)
from .skills_cmd import skills_app
from .sync import LinkState, find_project, find_workspace, follow_move, pull

app = typer.Typer(help="Multi-agent project management for any repo (init or connect).")


@app.command("_local-fx", hidden=True)
def local_fx(
    profile: Path = typer.Option(..., "--profile", exists=True, file_okay=False),
    browser_config: Path | None = typer.Option(None, "--browser-config", exists=True, dir_okay=False),
    steer_dir: Path | None = typer.Option(None, "--steer-dir"),
) -> None:
    """Internal entry point also bundled by the standalone desktop CLI."""
    import asyncio

    from .fx_local import run

    raise typer.Exit(asyncio.run(run(profile, browser_config, steer_dir)))


@app.command("_local-claude", hidden=True)
def local_claude(browser_config: Path | None = typer.Option(None, "--browser-config", exists=True, dir_okay=False),
                 model: str | None = typer.Option(None, "--model")) -> None:
    """Internal entry point also bundled by the standalone desktop CLI."""
    import asyncio

    from .claude_local import run

    raise typer.Exit(asyncio.run(run(browser_config, model)))


@app.command("_local-codex", hidden=True)
def local_codex(browser_config: Path | None = typer.Option(None, "--browser-config", exists=True, dir_okay=False)) -> None:
    """Internal entry point also bundled by the standalone desktop CLI."""
    from .codex_local import run

    raise typer.Exit(run(browser_config))


@app.command("_local-antigravity", hidden=True)
def local_antigravity(
    browser_config: Path | None = typer.Option(None, "--browser-config", exists=True, dir_okay=False),
    model: str | None = typer.Option(None, "--model"),
) -> None:
    """Internal entry point also bundled by the standalone desktop CLI."""
    from .agy_local import run

    raise typer.Exit(run(browser_config, model))


task_app = typer.Typer(help="Create, list, and update tasks on the project board.")
calendar_app = typer.Typer(help="Calendar views derived from task due/scheduled dates.")
handoff_app = typer.Typer(help="Hand-off instructions for coding agents (Claude Code, Codex).")
app.add_typer(task_app, name="task")
app.add_typer(calendar_app, name="calendar")
app.add_typer(handoff_app, name="handoff")
issue_app = typer.Typer(help="Work the platform issue board (needs `dotrix link`).")
app.add_typer(issue_app, name="issue")
architecture_app = typer.Typer(help="Project setup: the architecture overview (owners and admins).")
app.add_typer(architecture_app, name="architecture")
app.add_typer(codes_app, name="codes")
app.add_typer(skills_app, name="skills")
worktree_app = typer.Typer(help="Snapshot, clean up, and restore managed local Code worktrees.")
app.add_typer(worktree_app, name="worktree")

ProjectOpt = typer.Option(".", "--project", "-p", help="Registered project name or path.")
AuthorOpt = typer.Option("human", "--author", "-a", help="Who is making this change (shown in the task log).")


def _resolve_project(project: str) -> ProjectConfig:
    """`project` may be a registered name (from `init`/`connect`) or a path."""
    return ProjectConfig.load(os.path.abspath(registry.resolve(project)))


def _echo_protection(report: dict) -> None:
    if not report.get("git_repo"):
        typer.echo(f"  .dotrix/ kept out of git: {report.get('note')}")
        return
    typer.echo(f"  .dotrix/ kept out of git: folder .gitignore, .git/info/exclude "
               f"({report['exclude']}), pre-commit hook ({report['hook']})")
    leaks = report.get("tracked_leaks") or []
    if leaks:
        typer.secho(
            "  WARNING: git already tracks dotrix files (committed earlier):\n    "
            + "\n    ".join(leaks[:10]) + ("\n    ..." if len(leaks) > 10 else "")
            + "\n  Remove them from the repo (files stay on disk):\n"
            "    git rm -r --cached " + " ".join(sorted({p.split("/")[0] for p in leaks}))
            + " && git commit -m 'Stop tracking dotrix files'\n"
            "  They remain in earlier commits; if the repo is public, treat that content as exposed.",
            fg=typer.colors.YELLOW,
        )


def _json_line(event: dict) -> None:
    """One JSON object per line on stdout, flushed: what a program running this one reads."""
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def _fail(msg: str) -> None:
    typer.secho(msg, fg=typer.colors.RED, err=True)
    raise typer.Exit(1)


# ---------------------------------------------------------------------------
# Project setup
# ---------------------------------------------------------------------------
@app.command()
def init(
    path: str = typer.Argument(".", help="Repo root to initialize."),
    local: bool = typer.Option(False, "--local", help="Local only: .dotrix/ on this machine, no platform."),
    workspace: str | None = typer.Option(None, "--workspace", "-w", help="Workspace slug, name, or ID."),
    url: str | None = typer.Option(None, "--api-url", help="Platform API URL."),
):
    """Set up a NEW project on the platform (owners and admins) and link this folder to it.
    Runs `git init` if needed. `--local` keeps everything on this machine instead."""
    if not local:
        _platform_setup(path, workspace, url, new_repo=True)
        return
    path = os.path.abspath(path)
    name = typer.prompt("Project name")
    description = typer.prompt("One-line description", default="")
    config = ProjectConfig(name=name, description=description, root_dir=path)
    report = scaffold(config)
    registry.register(name, path)
    typer.echo(f"Initialized {config.dotrix_dir} (registered as '{name}')")
    _echo_protection(report)
    typer.echo("Tip: `dotrix handoff install --register` connects Claude Code / Codex via MCP.")


@app.command()
def connect(
    path: str = typer.Argument(".", help="The git repo to connect (default: this folder)."),
    local: bool = typer.Option(False, "--local", help="Local only: .dotrix/ on this machine, no platform."),
    workspace: str | None = typer.Option(None, "--workspace", "-w", help="Workspace slug, name, or ID."),
    project_key: str | None = typer.Option(None, "--project", "-p", help="Link to this project key."),
    url: str | None = typer.Option(None, "--api-url", help="Platform API URL."),
):
    """Connect an existing git repo on this machine to its platform project.

    Finds the project by the repo's remote and links this working copy: pull .dotrix/,
    keep it out of git. Nothing about the project changes, so every engineer can connect
    their own checkout. If no project uses this repo yet, an owner or admin can set it up
    here; members are asked to have one do that first. `--local` keeps everything local."""
    if not local:
        _platform_connect(path, workspace, project_key, url)
        return
    path = os.path.abspath(path)
    name = typer.prompt("Project name", default=os.path.basename(path.rstrip("/")))
    description = typer.prompt("One-line description", default="")
    config = ProjectConfig(name=name, description=description, root_dir=path)

    readme = None
    for candidate in ("README.md", "readme.md", "README.rst"):
        candidate_path = os.path.join(path, candidate)
        if os.path.exists(candidate_path):
            with open(candidate_path) as f:
                readme = f.read()
            break

    report = scaffold(config, existing_readme=readme)
    registry.register(name, path)
    suffix = " (README imported into project.md)" if readme else ""
    typer.echo(f"Connected {path} -> {config.dotrix_dir}{suffix}, registered as '{name}'")
    _echo_protection(report)


@app.command()
def projects():
    """List every project you've `init` or `connect`-ed, by name."""
    known = registry.list_projects()
    if not known:
        typer.echo("No projects registered yet. Run `dotrix init` or `dotrix connect`.")
        return
    for name, path in known.items():
        typer.echo(f"{name}  ->  {path}")


@app.command()
def protect(project: str = ProjectOpt):
    """(Re)apply the protections that keep .dotrix/ out of git, and report
    any dotrix files git already tracks. Run after `git init` or cloning."""
    config = _resolve_project(project)
    _echo_protection(git_protect(config.root_dir, config.dotrix_dir))


@app.command("mcp")
def mcp_cmd(
    project: str = ProjectOpt,
    assignee: str = typer.Option("claude-code", "--assignee",
                                 help='Who this client acts as on the board, e.g. "claude-code" or "codex".'),
):
    """Run the MCP server (stdio) for Claude Code, Codex, or any MCP client.
    Normally started by the tool itself; see `dotrix handoff install`."""
    from .mcp_server import run as run_mcp  # lazy: only this command needs the mcp package
    run_mcp(_resolve_project(project), assignee)


@app.command("docs-add")
def docs_add(
    files: list[str] = typer.Argument(..., help="Docs to ingest, any extension (docx, pdf, pptx, xlsx, md, txt...)."),
    project: str = ProjectOpt,
):
    """Add project docs, normalized to markdown whatever the format. On a linked repo they're
    uploaded to the platform (project setup: owners and admins) and pulled back."""
    config = _resolve_project(project)
    state = LinkState.load(config.dotrix_dir)
    if state is not None:
        _, _, client = _linked(project)
        base = f"/workspaces/{state.workspace_id}/projects/{state.project_id}/documents"
        failed = 0
        for f in files:
            with open(f, "rb") as fh:
                doc = _platform_call(
                    lambda f=f, fh=fh: client.request("POST", base, files={"file": (os.path.basename(f), fh)})
                )
            doc = _wait_for_conversion(client, f"{base}/{doc['id']}", doc) if doc.get("id") else doc
            if doc.get("status", "ready") == "ready":
                typer.echo(f"  {f} -> .dotrix/{doc['knowledge_path']} (v{doc['knowledge_version']})")
            elif doc["status"] == "failed":
                failed += 1
                typer.secho(f"  {f}: couldn't convert it: {doc.get('error')}", fg=typer.colors.RED)
            else:
                typer.secho(f"  {f}: still converting on the platform; `dotrix pull` fetches it later", dim=True)
        _echo_pull(_platform_call(lambda: pull(client, state, config.dotrix_dir)))
        if failed:
            raise typer.Exit(1)
        return
    for f in files:
        normalized = ingest_doc(config, f)
        typer.echo(f"  {f} -> .dotrix/{normalized}")


CONVERSION_WAIT_SECONDS = 300


_sleep = time.sleep  # (tests replace it)


def _wait_for_conversion(client: PlatformClient, url: str, doc: dict) -> dict:
    """The platform converts uploads in the background: wait (a while) until it's done."""
    delay, waited = 0.5, 0.0
    while doc.get("status") == "converting" and waited < CONVERSION_WAIT_SECONDS:
        _sleep(delay)
        waited += delay
        delay = min(delay * 1.5, 3.0)
        doc = _platform_call(lambda: client.get(url))
    return doc


# ---------------------------------------------------------------------------
# Talking to the PM agent
# ---------------------------------------------------------------------------
LocalOpt = typer.Option(False, "--local", help="Use the local engine even if this repo is linked.")


@app.command()
def brief(project: str = ProjectOpt, local: bool = LocalOpt):
    """One-shot: ask the PM agent for a project briefing (Chat Mode, no writes expected).
    On a linked repo this is the platform's briefing, which is read-only."""
    config = _resolve_project(project)
    if not local and LinkState.load(config.dotrix_dir) is not None:
        _platform_brief(project)
        return
    agent = build_agent(config, checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": str(uuid.uuid4())}}
    result = agent.invoke({"messages": [{"role": "user", "content": "Give me my project briefing."}]}, cfg)
    if approvals.has_pending(result):
        # A briefing shouldn't write. If it tries, refuse rather than prompt.
        result = agent.invoke(approvals.resume_command(
            result, "reject", "Briefings are read-only. Don't write anything."), cfg)
    typer.echo(result["messages"][-1].content)


# Who can answer in the platform's chat (`agent` on a run).
CHAT_AGENTS = ("auto", "product", "architecture", "research", "reviewer", "documentation")
# `auto`, a built-in, or a custom agent's handle; the platform says whether the project has it.
AGENT_HANDLE = re.compile(r"^(auto|[a-z][a-z0-9-]{1,30})$")


@app.command()
def chat(
    project: str = ProjectOpt,
    local: bool = LocalOpt,
    thread: str | None = typer.Option(None, "--thread", help="Continue a platform conversation."),
    agent: str = typer.Option(
        "auto",
        "--agent",
        help="Who answers: auto (the project manager and the specialists it needs), or an agent's handle: "
        "product, architecture, research, reviewer, documentation, or one of the project's own "
        "(`dotrix agents`). Change it in the chat with /agent NAME.",
    ),
    model: str | None = typer.Option(
        None, "--model", help="The model for a new conversation (provider:model); it stays for the whole conversation."
    ),
    mode: str | None = typer.Option(
        None,
        "--mode",
        help="Work mode: discuss, plan, build (Nova can hand an issue to Kai) or review. Default: the "
        "conversation's last, else discuss. Change it in the chat with /mode NAME.",
    ),
    approvals: str | None = typer.Option(
        None,
        "--approvals",
        help="Approval mode: manual, accept-edits or auto (you get the lowest of this, the workspace's cap "
        "and yours). Change it in the chat with /approvals NAME.",
    ),
    runtime: str | None = typer.Option(
        None, "--runtime", help="The chat runtime for a new conversation: fx (the default) or deepagents."
    ),
):
    """Interactive session. Any write pauses for your approval. That pause IS Action Mode.

    On a linked repo you talk to the platform's agents: every change they want is shown
    here (with a diff for files) and you approve or reject it inline. Otherwise it runs
    the local engine; safe alongside `dotrix run --background` jobs and coding agents."""
    if not AGENT_HANDLE.match(agent):
        raise typer.BadParameter(f"use auto or an agent's handle, e.g. {', '.join(CHAT_AGENTS[1:])}", param_hint="--agent")
    if model and thread:
        raise typer.BadParameter(
            "a conversation keeps the model it started with; leave out --thread to start a new one",
            param_hint="--model",
        )
    if runtime and thread:
        raise typer.BadParameter(
            "a conversation keeps the runtime it started with; leave out --thread to start a new one",
            param_hint="--runtime",
        )
    work_mode = _work_mode(mode) if mode else None
    if mode and work_mode is None:
        raise typer.BadParameter(f"use one of {', '.join(WORK_MODES)}", param_hint="--mode")
    approval_mode = _approval_mode(approvals) if approvals else None
    if approvals and approval_mode is None:
        raise typer.BadParameter("use manual, accept-edits or auto", param_hint="--approvals")
    if runtime and runtime.strip().lower() not in RUNTIMES:
        raise typer.BadParameter(f"use one of {', '.join(RUNTIMES)}", param_hint="--runtime")
    config = _resolve_project(project)
    if not local and LinkState.load(config.dotrix_dir) is not None:
        _platform_chat(
            project,
            thread,
            agent=agent,
            model=model,
            work_mode=work_mode,
            approval_mode=approval_mode,
            runtime=runtime.strip().lower() if runtime else None,
        )
        return
    if agent != "auto" or model or mode or approvals or runtime:
        typer.secho(
            "--agent, --model, --mode, --approvals and --runtime are for the platform; the local engine uses its own setup.",
            dim=True,
        )
    checkpoint_path = os.path.join(config.dotrix_dir, "checkpoints.sqlite")

    with SqliteSaver.from_conn_string(checkpoint_path) as checkpointer:
        agent = build_agent(config, checkpointer=checkpointer)
        cfg = {"configurable": {"thread_id": str(uuid.uuid4())}}

        typer.echo(f"Connected to {config.name}. Ctrl+C to exit.\n")
        while True:
            try:
                user_msg = typer.prompt(">")
            except (KeyboardInterrupt, EOFError, typer.Abort):
                break
            result = agent.invoke({"messages": [{"role": "user", "content": user_msg}]}, cfg)
            _drain_interrupts(agent, result, cfg)


def _drain_interrupts(agent, result: dict, cfg: dict) -> None:
    """Show every pending action, collect one decision each, resume. Repeat
    until the run finishes (a resumed run can pause again)."""
    while approvals.has_pending(result):
        actions = approvals.pending_actions(result)
        decisions, message = [], None
        for i, action in enumerate(actions, 1):
            typer.echo(f"\n[Action requested {i}/{len(actions)}]\n{approvals.format_action(action)}\n")
            d = typer.prompt("approve / reject", default="approve").strip().lower()
            while d not in ("approve", "reject"):
                d = typer.prompt("Please type approve or reject", default="approve").strip().lower()
            if d == "reject" and message is None:
                message = typer.prompt("Why? (sent to the agent)", default="", show_default=False) or None
            decisions.append(d)
        result = agent.invoke(approvals.resume_command(actions, decisions, message), cfg)
    typer.echo(f"\n{result['messages'][-1].content}\n")


# ---------------------------------------------------------------------------
# Background jobs
# ---------------------------------------------------------------------------
@app.command()
def run(
    instruction: str = typer.Argument(..., help="What should the PM agent do?"),
    project: str = ProjectOpt,
    background: bool = typer.Option(
        False, "--background", "-b",
        help="Return immediately; check progress with `dotrix jobs`. Several can run at once.",
    ),
    thread: str | None = typer.Option(None, "--thread", help="Continue a platform conversation."),
    local: bool = LocalOpt,
):
    """Kick off a task without an interactive session. Can run concurrently
    with `dotrix chat` or other `run` jobs on the same project.

    On a linked repo it runs on the platform: in the foreground the reply streams here and
    changes wait for your approval inline; with --background it runs on the server and
    `dotrix jobs` / `jobs-approve` pick it up later, from any terminal (or the web app)."""
    config = _resolve_project(project)
    if not local and LinkState.load(config.dotrix_dir) is not None:
        _platform_run(project, instruction, background, thread)
        return
    job = start_job(config, instruction, background)
    if background:
        typer.echo(f"Started job {job['id']} ({job['status']}). Log: {job['log_path']}")
    elif job["status"] == "awaiting_approval":
        typer.echo(f"[job {job['id']}] awaiting approval:")
        for a in job.get("pending_actions") or []:
            typer.echo(approvals.format_action(a) + "\n")
        typer.echo(f"Resume with: dotrix jobs-approve {job['id']} --project {project}")
    elif job["status"] == "failed":
        _fail(f"[job {job['id']}] failed: {job.get('error')}")
    else:
        typer.echo(job.get("result", ""))


@app.command()
def triage(
    report: str = typer.Argument(None, help="The report; leave it out to read it from stdin"),
    project: str = ProjectOpt,
):
    """Have the platform's agents triage a bug report or request: they look for duplicates, then
    propose the issue (or a comment on the existing one), which you approve here."""
    if not report:
        report = sys.stdin.read()
    if not report.strip():
        raise typer.BadParameter("give the report as an argument or on stdin", param_hint="REPORT")
    _platform_start(project, lambda agent: agent.triage(report.strip()))


@app.command()
def review(key: str = typer.Argument(..., help="The issue, e.g. KUN-12"), project: str = ProjectOpt):
    """Have the Reviewer check an issue against its acceptance criteria: it recommends closing it
    or sending it back, with each unmet criterion as a finding."""
    _platform_start(project, lambda agent: agent.review(key.upper()))


@app.command("agents")
def agents_list(project: str = ProjectOpt):
    """The agents a linked project has: the built-ins (as its workspace or it has changed them)
    and its custom agents. Pick one with `dotrix chat --agent HANDLE`."""
    _, state, client = _linked(project)
    agents = _platform_call(lambda: client.get(f"/workspaces/{state.workspace_id}/projects/{state.project_id}/agents"))
    labels = {"built_in": "built-in", "customised": "customised", "custom": "custom"}
    width = max((len(a["handle"]) for a in agents), default=0) + 1
    for a in agents:
        where = " (this project)" if a.get("scope") == "project" else ""
        typer.echo(f"@{a['handle']:<{width}} {a['name']}  [{labels.get(a['source'], a['source'])}{where}]")
        if a.get("description"):
            typer.secho(f"  {' ' * width}{a['description']}", dim=True)


@app.command("jobs")
def jobs_list(
    project: str = ProjectOpt,
    limit: int = typer.Option(20, "--limit", "-n", min=1, max=100, help="How many (platform runs)."),
    local: bool = LocalOpt,
):
    """List every job for a project: running, awaiting approval, failed, or done.
    On a linked repo: the project's recent agent runs on the platform, anyone's."""
    config = _resolve_project(project)
    if not local and LinkState.load(config.dotrix_dir) is not None:
        _platform_jobs(project, limit)
        return
    jobs = list_jobs(config)
    if not jobs:
        typer.echo('No jobs yet. Start one with `dotrix run "..." --background`.')
        return
    for job in jobs:
        typer.echo(f"{job['id']}  [{job['status']}]  {job['instruction']}")


@app.command("jobs-approve")
def jobs_approve(
    job_id: str = typer.Argument(...),
    project: str = ProjectOpt,
    reject: bool = typer.Option(False, "--reject", help="Reject instead of approve."),
    message: str | None = typer.Option(None, "--message", "-m", help="Reason, sent to the agent on reject."),
    background: bool = typer.Option(True, "--background/--foreground"),
    local: bool = LocalOpt,
):
    """Approve or reject everything a paused job is waiting on, from any terminal.
    On a linked repo, JOB_ID is a platform run; --foreground follows it afterwards."""
    config = _resolve_project(project)
    if not local and LinkState.load(config.dotrix_dir) is not None:
        _platform_jobs_approve(project, job_id, reject, message, background)
        return
    pending = get_job(config, job_id).get("pending_actions") or []
    for a in pending:
        typer.echo(approvals.format_action(a) + "\n")
    decision = "reject" if reject else "approve"
    try:
        job = resume_job(config, job_id, decision, background, reject_message=message)
    except ValueError as e:
        _fail(str(e))
    typer.echo(f"Job {job_id} -> {job['status']}")


@app.command("jobs-stop")
def jobs_stop(job_id: str = typer.Argument(...), project: str = ProjectOpt):
    """Stop a platform run that's queued or working (yours, or any as an owner or admin).
    The conversation can carry on afterwards."""
    _, agent = _platform_agent(project)
    run = _platform_call(lambda: agent.stop(job_id))
    typer.echo(f"Run {job_id} -> {run['status']}: {run.get('error') or ''}".rstrip(": "))


# ---------------------------------------------------------------------------
# Coding on this computer
# ---------------------------------------------------------------------------
class _AsyncApi:
    """The platform client for the runner's async loop (each call in a thread)."""

    def __init__(self, client: PlatformClient) -> None:
        self.client = client

    async def post(self, path: str, body: object = None) -> object:
        import asyncio

        return await asyncio.to_thread(self.client.post, path, body)


@app.command("runner")
def runner_command(
    project: str = ProjectOpt,
    tool: str = typer.Option(None, "--tool", help="claude-code, opencode, codex, fx or antigravity (default: the first found here)"),
    command: str = typer.Option(None, "--command", help="Any other command instead: the brief on stdin, its output as events"),
    once: bool = typer.Option(False, "--once", help="Code at most one waiting turn, then exit"),
    poll: float = typer.Option(5.0, "--poll", help="Seconds between asks for a turn"),
    parallel: int = typer.Option(
        None, "--parallel", min=1, max=16,
        help="How many turns to code at once (each session in a worktree of its own; 1 codes them one after another). "
             "Default: one per 4 GB of this computer's memory, 1 to 4",
    ),
    name: str = typer.Option(None, "--name", help="This checkout's name on the platform (default: the hostname and folder)"),
    worktrees: Path = typer.Option(None, "--worktrees", help="Where turns' worktrees go (default: ~/.dotrix/worktrees)"),
    as_json: bool = typer.Option(False, "--json", help="A JSON line per event, for a program running this one (the desktop app)"),
    isolation: str = typer.Option(
        "auto",
        "--isolation",
        help="auto: in a Docker sandbox when `sbx` is installed (it may run commands there), else a worktree only "
        "(native sandbox commands where supported, otherwise edits only); sbx: require it; none: never use sbx",
    ),
):
    """Code your local turns on this computer: each in a worktree of this checkout, in a Docker sandbox
    when `sbx` is installed (its key from your own `sbx secret` store), else with the coding tool signed
    in here (never a key or token from the platform). The platform pushes what's accepted.
    Start a local turn with `dotrix code KEY`, or "On my computer" in the web app."""
    import asyncio

    from .runner import LocalRunner, default_parallel

    def say(text: str) -> None:
        if as_json:
            _json_line({"event": "log", "text": text})
        else:
            typer.echo(text)

    config, state, client = _linked(project)
    runner = LocalRunner(
        _AsyncApi(client), Path(config.root_dir), state.workspace_id, state.project_id, tool=tool, command=command,
        isolation=isolation.strip().lower(), echo=say, parallel=parallel or default_parallel(),
        notify=_json_line if as_json else (lambda event: None), **({"name": name} if name else {}), **({"worktrees": worktrees} if worktrees else {}),
    )
    try:
        registered = asyncio.run(runner.register())
    except (PlatformError, RuntimeError) as exc:
        _fail(str(exc))
    how = ("each in a Docker sandbox of its own (it may run commands there)" if registered.get("isolation") == "sbx"
           else "each in a worktree of its own (commands require a supported native sandbox; "
                "other tools edit files only)")
    say(f"{registered['name']}: coding {state.project_key} turns with {', '.join(registered['tools'])}, {how}")
    try:
        if once:
            if not asyncio.run(runner.once()):
                say("Nothing waits for this computer")
        else:
            say("Waiting for turns (Ctrl-C to stop)…")
            asyncio.run(runner.serve(poll_seconds=poll))
    except KeyboardInterrupt:
        say("Stopped; a turn in progress needs recovery once its lease lapses")
    except PlatformError as exc:
        _fail(str(exc))


@app.command("remote")
def remote_command(
    prompt: str | None = typer.Argument(None, help="Optional initial prompt to start a local session right away"),
    project: str = ProjectOpt,
    issue: str | None = typer.Option(None, "--issue", help="Link the new local session to a board issue key (e.g. KUN-12)"),
    session: str | None = typer.Option(None, "--session", help="Attach to an existing session by id prefix or issue key"),
    tool: str | None = typer.Option(None, "--tool", help="claude-code, opencode, codex, fx or antigravity (default: the first found here)"),
    approvals: str | None = typer.Option(None, "--approvals", help="Approval mode: manual, accept-edits or auto"),
    branch: str | None = typer.Option(None, "--branch", help="Base branch for a new standalone session"),
    open_browser: bool = typer.Option(False, "--open", help="Open the live web session URL in your browser"),
    web_url: str | None = typer.Option(None, "--web-url", help="Override the Dotrix Web URL (or set DOTRIX_WEB_URL)"),
    once: bool = typer.Option(False, "--once", help="Run at most one turn, then exit"),
    poll: float = typer.Option(5.0, "--poll", help="Seconds between polls for follow-up turns"),
    parallel: int | None = typer.Option(None, "--parallel", min=1, max=16, help="Max concurrent turns on this machine"),
    name: str | None = typer.Option(None, "--name", help="This computer's name on the platform"),
    worktrees: Path | None = typer.Option(None, "--worktrees", help="Where turns' worktrees go (default: ~/.dotrix/worktrees)"),
    as_json: bool = typer.Option(False, "--json", help="Emit one JSON line per event"),
    isolation: str = typer.Option("auto", "--isolation", help="auto, sbx, or none"),
):
    """Bridge local coding sessions to Dotrix Web so you can watch, steer, and follow up from any browser."""
    import asyncio
    import webbrowser

    from .remote import (
        enable_remote_control,
        resolve_workspace_slug,
        session_web_url,
        start_remote_session,
        web_base_url,
    )
    from .runner import LocalRunner, default_parallel

    def say(text: str) -> None:
        if as_json:
            _json_line({"event": "log", "text": text})
        else:
            typer.echo(text)

    config, state, client = _linked(project)
    slug = resolve_workspace_slug(client, state.workspace_id)
    base_web = web_base_url(state.api_url, override=web_url)
    seen_sessions: set[str] = set()

    def on_event(event: dict) -> None:
        if as_json:
            _json_line(event)
            return
        if event.get("event") == "turn" and event.get("session_id"):
            sid = str(event["session_id"])
            if sid not in seen_sessions:
                seen_sessions.add(sid)
                typer.echo(f"  View on web: {session_web_url(base_web, slug, state.project_key, sid)}")

    runner = LocalRunner(
        _AsyncApi(client), Path(config.root_dir), state.workspace_id, state.project_id, tool=tool,
        isolation=isolation.strip().lower(), echo=say, parallel=parallel or default_parallel(),
        notify=on_event, **({"name": name} if name else {}), **({"worktrees": worktrees} if worktrees else {}),
    )
    try:
        registered = asyncio.run(runner.register())
        enable_remote_control(client)
        session_id, started = start_remote_session(
            client, state, prompt=prompt, issue=issue, session=session, tool=tool, approvals=approvals, branch=branch,
        )
    except (PlatformError, RuntimeError, ValueError) as exc:
        _fail(str(exc))

    live_url = session_web_url(base_web, slug, state.project_key, session_id)
    if session_id:
        seen_sessions.add(session_id)
    if as_json:
        _json_line({
            "event": "remote",
            "url": live_url,
            "session_id": session_id,
            "run_id": started["id"] if started else None,
            "runner_id": registered["id"],
            "tools": registered["tools"],
        })
    else:
        say(f"Kai remote bridge active on {registered['name']}")
        say(f"View on Dotrix Web: {live_url}")
    if open_browser:
        webbrowser.open(live_url)

    try:
        if once:
            if not asyncio.run(runner.once()):
                say("No turn waiting for this computer")
        else:
            say("Connected — send follow-ups, steer, or stop from Dotrix Web (Ctrl-C to disconnect)…")
            asyncio.run(runner.serve(poll_seconds=poll))
    except KeyboardInterrupt:
        say("Disconnected; any turn in progress will need recovery once its lease lapses")
    except PlatformError as exc:
        _fail(str(exc))


def _recovery_paths(project: str, session: uuid.UUID, root: Path | None) -> tuple[Path, Path]:
    from .runner import managed_worktree_path

    config = _resolve_project(project)
    state = LinkState.load(config.dotrix_dir)
    if state is None:
        _fail("Link this checkout to a Dotrix project before recovering a worktree.")
    return Path(config.root_dir), managed_worktree_path(
        root or Path.home() / ".dotrix" / "worktrees", state.project_id, str(session),
    )


@worktree_app.command("snapshot")
def worktree_snapshot(
    session: uuid.UUID = typer.Argument(..., help="The full Code session ID."),
    project: str = ProjectOpt,
    worktrees: Path | None = typer.Option(None, "--worktrees", help="The root used by this project's runner."),
) -> None:
    """Save a snapshot in this checkout's Git object store."""
    import asyncio

    from .worktree_recovery import snapshot_worktree

    repo, tree = _recovery_paths(project, session, worktrees)
    try:
        snapshot = asyncio.run(snapshot_worktree(repo, tree))
    except (OSError, RuntimeError) as exc:
        _fail(str(exc))
    typer.echo(f"Saved local worktree snapshot {snapshot} for {session}.")


@worktree_app.command("cleanup")
def worktree_cleanup(
    session: uuid.UUID = typer.Argument(..., help="The full Code session ID."),
    project: str = ProjectOpt,
    worktrees: Path | None = typer.Option(None, "--worktrees", help="The root used by this project's runner."),
) -> None:
    """Save a recovery point and remove a clean managed worktree."""
    import asyncio

    from .worktree_recovery import cleanup_worktree

    repo, tree = _recovery_paths(project, session, worktrees)
    try:
        asyncio.run(cleanup_worktree(repo, tree))
    except (OSError, RuntimeError) as exc:
        _fail(str(exc))
    typer.echo(f"Removed the clean worktree at {tree}. Use worktree restore with --cleanup to recover it.")


@worktree_app.command("restore")
def worktree_restore(
    session: uuid.UUID = typer.Argument(..., help="The full Code session ID."),
    project: str = ProjectOpt,
    worktrees: Path | None = typer.Option(None, "--worktrees", help="The root used by this project's runner."),
    cleanup: bool = typer.Option(False, "--cleanup", help="Restore the recovery point saved by cleanup."),
) -> None:
    """Recreate a missing worktree and stage its saved changes."""
    import asyncio

    from .worktree_recovery import restore_worktree

    repo, tree = _recovery_paths(project, session, worktrees)
    try:
        asyncio.run(restore_worktree(repo, tree, cleanup=cleanup))
    except (OSError, RuntimeError) as exc:
        _fail(str(exc))
    typer.echo(f"Restored the worktree at {tree}. Saved changes are staged.")


@app.command("code")
def code_command(
    key: str = typer.Argument(..., help="The issue, e.g. KUN-42"),
    note: str = typer.Option(None, "--note", help="Anything to add for the agent"),
    cloud: bool = typer.Option(False, "--cloud", help="Code in the platform's sandbox instead of on this computer"),
    approvals: str | None = typer.Option(None, "--approvals", help="Approval mode: manual, accept-edits or auto"),
    model: str | None = typer.Option(None, "--model", help="The provider:model to code on (default: your default model)"),
    plan_only: bool = typer.Option(False, "--plan-only", help="Ask for a Plan turn: Kai reads the repository and returns a plan, changing nothing (needs --cloud)"),
    wait: bool = typer.Option(False, "--wait", help="Wait here for the turn, printing its steps"),
    project: str = ProjectOpt,
):
    """Ask Kai to code an issue: on this computer (run `dotrix runner` here), or with --cloud on the
    platform. It waits for an approval unless your approval mode lets it start at once. With
    --plan-only Kai makes a plan first, without changing anything; build from it later with
    `dotrix codes follow KEY "..." --plan TURN`. Then `dotrix codes show KEY` shows the session."""
    if plan_only and not cloud:
        _fail("A Plan turn runs in the platform's sandbox: add --cloud")
    approval_mode = _approval_mode(approvals) if approvals else None
    if approvals and approval_mode is None:
        raise typer.BadParameter("use manual, accept-edits or auto", param_hint="--approvals")
    _, state, client = _linked(project)
    base = f"/workspaces/{state.workspace_id}/projects/{state.project_id}/coding"
    body: dict = {"note": note, "location": "cloud" if cloud else "local"}
    if approval_mode:
        body["approval_mode"] = approval_mode
    if model:
        body["model"] = model
    if plan_only:
        body["work_mode"] = "plan"
    run = _platform_call(lambda: client.post(f"{base}/issues/{key.strip().upper()}/runs", body))
    where = "the platform" if cloud else "your computer"
    waiting = "waits for an approval" if run["status"] == "awaiting_approval" else "is queued"
    typer.echo(f"{run['issue_key']}: Kai's {'Plan ' if plan_only else ''}turn on {where} {waiting} (run {run['id']})")
    if wait and run["status"] != "awaiting_approval":
        from . import codes

        codes._wait(sys.modules[__name__], codes.Codes(client, state), run)


# ---------------------------------------------------------------------------
# Task board
# ---------------------------------------------------------------------------
def _print_task_row(t: T.Task) -> None:
    due = f"due {t.due}" if t.due else ""
    who = t.assignee or "unassigned"
    deps = f"after {','.join(t.depends_on)}" if t.depends_on else ""
    extras = "  ".join(x for x in (due, deps) if x)
    typer.echo(f"{t.id}  [{t.status:<11}] {t.priority:<6} {who:<12} {t.title}  {extras}".rstrip())


def _emit(task: T.Task, as_json: bool) -> None:
    if as_json:
        typer.echo(json.dumps({"task": task.to_dict()}, indent=2))
    else:
        _print_task_row(task)


@task_app.command("create")
def task_create(
    title: str = typer.Argument(...),
    description: str = typer.Option("", "--description", "-d"),
    priority: str = typer.Option("medium", "--priority", help="low | medium | high | urgent"),
    assignee: str | None = typer.Option(None, "--assignee"),
    due: str | None = typer.Option(None, "--due", help="YYYY-MM-DD"),
    scheduled: str | None = typer.Option(None, "--scheduled", help="YYYY-MM-DD or ISO datetime"),
    depends_on: str | None = typer.Option(None, "--depends-on", help="Comma-separated task ids"),
    labels: str | None = typer.Option(None, "--labels", help="Comma-separated"),
    author: str = AuthorOpt,
    as_json: bool = typer.Option(False, "--json"),
    project: str = ProjectOpt,
):
    """Create a task."""
    config = _resolve_project(project)
    try:
        t = T.create_task(config, title, description=description, priority=priority,
                          assignee=assignee, due=due, scheduled=scheduled,
                          depends_on=depends_on, labels=labels, author=author)
    except ValueError as e:
        _fail(str(e))
    _emit(t, as_json)


@task_app.command("list")
def task_list(
    status: str | None = typer.Option(None, "--status"),
    assignee: str | None = typer.Option(None, "--assignee"),
    label: str | None = typer.Option(None, "--label"),
    all_: bool = typer.Option(False, "--all", help="Include done tasks."),
    ready: bool = typer.Option(False, "--ready", help="Only tasks that could start right now."),
    as_json: bool = typer.Option(False, "--json"),
    project: str = ProjectOpt,
):
    """List tasks, highest priority first (done tasks hidden unless --all or --status done)."""
    config = _resolve_project(project)
    if ready:
        items = T.ready_tasks(config, assignee)
    else:
        items = T.list_tasks(config, status=status, assignee=assignee, label=label,
                             include_done=all_ or status == "done")
    if as_json:
        typer.echo(json.dumps({"tasks": [t.to_dict() for t in items]}, indent=2))
        return
    if not items:
        typer.echo("No matching tasks.")
    for t in items:
        _print_task_row(t)


@task_app.command("show")
def task_show(
    task_id: str = typer.Argument(...),
    as_json: bool = typer.Option(False, "--json"),
    project: str = ProjectOpt,
):
    """Show one task in full, including its log."""
    config = _resolve_project(project)
    try:
        t = T.get_task(config, task_id)
    except (FileNotFoundError, ValueError) as e:
        _fail(str(e))
    if as_json:
        typer.echo(json.dumps({"task": t.to_dict()}, indent=2))
    else:
        typer.echo(t.to_markdown())


@task_app.command("update")
def task_update(
    task_id: str = typer.Argument(...),
    status: str | None = typer.Option(None, "--status"),
    priority: str | None = typer.Option(None, "--priority"),
    assignee: str | None = typer.Option(None, "--assignee"),
    due: str | None = typer.Option(None, "--due"),
    scheduled: str | None = typer.Option(None, "--scheduled"),
    depends_on: str | None = typer.Option(None, "--depends-on"),
    labels: str | None = typer.Option(None, "--labels"),
    title: str | None = typer.Option(None, "--title"),
    description: str | None = typer.Option(None, "--description", "-d"),
    note: str | None = typer.Option(None, "--note", help="Appended to the task log."),
    author: str = AuthorOpt,
    as_json: bool = typer.Option(False, "--json"),
    project: str = ProjectOpt,
):
    """Change fields on a task. Only the flags you pass change."""
    config = _resolve_project(project)
    try:
        t = T.update_task(config, task_id, author=author, note=note, status=status,
                          priority=priority, assignee=assignee, due=due, scheduled=scheduled,
                          depends_on=depends_on, labels=labels, title=title,
                          description=description)
    except (FileNotFoundError, ValueError) as e:
        _fail(str(e))
    _emit(t, as_json)


@task_app.command("comment")
def task_comment(
    task_id: str = typer.Argument(...),
    text: str = typer.Argument(...),
    author: str = AuthorOpt,
    project: str = ProjectOpt,
):
    """Append a comment to a task's log."""
    config = _resolve_project(project)
    try:
        T.comment_task(config, task_id, text, author=author)
    except (FileNotFoundError, ValueError) as e:
        _fail(str(e))
    typer.echo(f"Commented on {T.norm_id(task_id)}")


@task_app.command("done")
def task_done(
    task_id: str = typer.Argument(...),
    review: bool = typer.Option(False, "--review", help="Hand back for review instead of closing."),
    note: str | None = typer.Option(None, "--note"),
    author: str = AuthorOpt,
    as_json: bool = typer.Option(False, "--json"),
    project: str = ProjectOpt,
):
    """Mark a task done (or, with --review, ready for review)."""
    config = _resolve_project(project)
    try:
        t = T.complete_task(config, task_id, author=author, note=note, to_review=review)
    except (FileNotFoundError, ValueError) as e:
        _fail(str(e))
    _emit(t, as_json)


@app.command("next")
def next_cmd(
    assignee: str = typer.Option(..., "--assignee", help='e.g. "claude-code" or "codex"'),
    claim: bool = typer.Option(False, "--claim", help="Assign it and move it to in_progress."),
    as_json: bool = typer.Option(False, "--json"),
    project: str = ProjectOpt,
):
    """What should ASSIGNEE work on next? Resumes its in-progress task first.

    Coding agents run this only when the user asks them to take the next task."""
    config = _resolve_project(project)
    t = T.next_task(config, assignee, claim=claim)
    if as_json:
        typer.echo(json.dumps({"task": t.to_dict() if t else None}, indent=2))
    elif t is None:
        typer.echo(f"Nothing ready for {assignee}.")
    else:
        typer.echo(t.to_markdown())


# ---------------------------------------------------------------------------
# Calendar + hand-off
# ---------------------------------------------------------------------------
@calendar_app.command("export")
def calendar_export(
    out: str | None = typer.Option(None, "--out", "-o", help="Default: .dotrix/calendar.ics"),
    open_only: bool = typer.Option(False, "--open-only", help="Leave done tasks off the calendar."),
    project: str = ProjectOpt,
):
    """Write an .ics file of every task with a due or scheduled date."""
    config = _resolve_project(project)
    path, n = export_calendar(config, out, include_done=not open_only)
    typer.echo(f"Wrote {n} task(s) to {path}")


@handoff_app.command("install")
def handoff_install(
    codex_assignee: str = typer.Option("codex", "--codex-assignee"),
    claude_assignee: str = typer.Option("claude-code", "--claude-assignee"),
    register: bool = typer.Option(False, "--register",
                                  help="Also register the MCP server with installed claude / codex CLIs."),
    project: str = ProjectOpt,
):
    """Connect Claude Code and Codex: git-excluded CLAUDE.md / AGENTS.md sections
    plus MCP registration in each tool's user-level config (nothing in the repo)."""
    config = _resolve_project(project)
    for fname, what in install_handoff(config, codex_assignee=codex_assignee,
                                       claude_assignee=claude_assignee,
                                       register_mcp=register).items():
        typer.echo(f"{fname}: {what}")

# ---------------------------------------------------------------------------
# Talking to the platform's agents (linked repos)
# ---------------------------------------------------------------------------
_DIFF_LINES = 60
_PREVIEW_LINES = 14


def _echo_diff(diff: str, limit: int | None = _DIFF_LINES) -> None:
    lines = diff.splitlines()
    for line in lines[:limit] if limit else lines:
        color = typer.colors.GREEN if line.startswith("+") and not line.startswith("+++") else (
            typer.colors.RED if line.startswith("-") and not line.startswith("---") else None
        )
        typer.secho(f"    {line}", fg=color)
    if limit and len(lines) > limit:
        typer.secho(f"    … {len(lines) - limit} more line(s); press v to see all", dim=True)


def _echo_approval(approval: dict, full: bool = False) -> None:
    args = approval.get("args") or {}
    if approval.get("diff"):
        _echo_diff(approval["diff"], None if full else _DIFF_LINES)
    elif approval["tool"] == "create_issue":
        facts = ", ".join(f"{k} {args[k]}" for k in ("priority", "parent", "assignee") if args.get(k))
        if facts:
            typer.echo(f"    {facts}")
        description = (args.get("description") or "").splitlines()
        for line in description if full else description[:_PREVIEW_LINES]:
            typer.echo(f"    {line}")
        if not full and len(description) > _PREVIEW_LINES:
            typer.secho("    … press v to see all", dim=True)
    else:
        shown = {k: v for k, v in args.items() if k not in ("key", "file_path")}
        text = json.dumps(shown, indent=2, ensure_ascii=False)
        typer.echo("\n".join(f"    {line}" for line in (text if full else text[:1500]).splitlines()))


def _ask_checkpoint(approval: dict):
    """The agent's plan before a large job: continue, change it, or stop."""
    args = approval.get("args") or {}
    typer.secho("\nThe plan, before going on:", bold=True)
    if args.get("summary"):
        typer.echo(args["summary"])
    for i, step in enumerate(args.get("plan") or [], 1):
        typer.echo(f"  {i}. {step}")
    while True:
        choice = typer.prompt("[c]ontinue, c[h]ange the plan, [s]top", default="c", show_default=False).strip()
        if choice in ("c", "continue"):
            return ("approve", None)
        if choice in ("h", "change"):
            changes = typer.prompt("What to change (sent to the agent)").strip()
            if changes:
                return ("steer", changes)
        if choice in ("s", "stop"):
            return ("reject", None)


def _note(text: str) -> None:
    typer.secho(text, dim=True)


def _ask_decision(approval: dict, index: int, total: int):
    if approval["tool"] == "checkpoint":
        return _ask_checkpoint(approval)
    target = f" -> {approval['target']}" if approval.get("target") else ""
    typer.secho(f"\n[{index}/{total}] The agents want to: {approval['tool']}{target}", bold=True)
    _echo_approval(approval)
    always = bool(approval.get("agent") and approval.get("action"))
    options = (
        "[a]pprove, [r]eject"
        + (", [A]pprove all" if total > 1 else "")
        + (f", a[l]ways allow @{approval['agent']} to do this" if always else "")
        + ", [v]iew in full"
    )
    while True:
        choice = typer.prompt(options, default="a", show_default=False).strip()
        if choice in ("a", "approve"):
            return ("approve", None)
        if choice == "l" and always:
            return "always-allow"
        if choice == "A" and total > 1:
            return "approve-all"
        if choice in ("r", "reject"):
            reason = typer.prompt("Why? (sent back to the agent)", default="", show_default=False).strip()
            return ("reject", reason or None)
        if choice == "v":
            _echo_approval(approval, full=True)


class _StreamPrinter:
    """Prints the PM's reply as it's written, and what it's doing meanwhile ("Reading
    roadmap.md…"): in a terminal as one status line that updates in place and clears when
    text comes; piped, as a dim line each. Keeps prompts on a line of their own."""

    def __init__(self, tty: bool | None = None) -> None:
        self.open_line = False
        self.status_shown = False
        self.thinking_open = False
        self.tty = sys.stdout.isatty() if tty is None else tty

    def __call__(self, text: str, new_message: bool) -> None:
        self.clear_status()
        if self.thinking_open:  # the reply starts on a line of its own after the thinking
            self.thinking_open = False
            self.finish_line()
            new_message = True
        if new_message:
            self.finish_line()
            typer.echo("")
        typer.echo(text, nl=False)
        sys.stdout.flush()
        self.open_line = not text.endswith("\n")

    def thinking(self, text: str) -> None:
        """More of the model's thinking, dimmed, on lines of its own before the reply."""
        self.clear_status()
        if not self.thinking_open:
            self.finish_line()
            typer.secho("Thinking: ", dim=True, nl=False)
            self.thinking_open = True
        typer.secho(text, dim=True, nl=False)
        sys.stdout.flush()
        self.open_line = not text.endswith("\n")

    def activity(self, label: str) -> None:
        self.thinking_open = False
        self.finish_line()
        if self.tty:
            # (color=True keeps the control codes: this branch only runs on a terminal.)
            typer.echo("\r\033[2K" + typer.style(f"{label}…", dim=True), nl=False, color=True)
            sys.stdout.flush()
            self.status_shown = True
        else:
            typer.secho(f"· {label}…", dim=True)

    def clear_status(self) -> None:
        if self.status_shown:
            typer.echo("\r\033[2K", nl=False, color=True)
            self.status_shown = False

    def finish_line(self) -> None:
        self.clear_status()
        if self.open_line:
            typer.echo("")
            self.open_line = False

    def deciding(self, decide):
        """`decide`, starting on a fresh line."""

        def wrapped(*args):
            self.finish_line()
            return decide(*args)

        return wrapped


def _echo_outcome(outcome: Outcome, printer: _StreamPrinter | None = None) -> None:
    if printer is not None:
        printer.finish_line()
    run = outcome.run
    if outcome.left_waiting:
        typer.secho(
            "\nThis change waits for an owner or admin to review it: they can approve or reject it "
            f"in the web app, and the run carries on then (run {run['id']}).",
            fg=typer.colors.YELLOW,
        )
    elif run.get("error_kind") == "model_limit":
        resets = f" It resets {_when(run['resumes_at'])}." if run.get("resumes_at") else ""
        typer.secho(
            f"\nThe run stopped at its model's limit.{resets} Type /continue to go on now, or /continue later "
            f"to go on once it resets (run {run['id']}).",
            fg=typer.colors.YELLOW,
        )
    elif run["status"] == "failed":
        typer.secho(f"\nThe run failed: {run.get('error')}", fg=typer.colors.RED)
    else:
        decided = [a for a in run.get("approvals", []) if a["status"] != "pending"]
        if not (run.get("reply") or "").strip():
            typer.secho("\n(The PM finished without writing a reply. Try asking again.)", dim=True)
        elif not outcome.reply_shown:
            typer.echo(f"\n{run['reply']}")
        _echo_research(run)
        if decided:
            approved = sum(a["status"] == "approved" for a in decided)
            typer.secho(f"({approved} change(s) approved, {len(decided) - approved} rejected)", dim=True)
        typer.echo("")


_CHECKS = {"supported": "supported", "weak": "weak support", "unsupported": "no quote found"}


def _echo_research(run: dict) -> None:
    """A research run's claims, each with how well its quotes were found in what was read, and
    the sources they cite (saving it as a note is in the web app)."""
    for output in run.get("outputs") or []:
        if output.get("kind") != "report":
            continue
        items = [i for i in output.get("items") or [] if i.get("state") != "dismissed"]
        found = [i for i in items if (i.get("check") or {}).get("status") != "unsupported"]
        assumed = [i for i in items if (i.get("check") or {}).get("status") == "unsupported"]
        for title, group in (("Findings", found), ("Assumptions (no quote found in the pages read)", assumed)):
            if not group:
                continue
            typer.secho(f"\n{title}:", bold=True)
            for item in group:
                data, check = item.get("data") or {}, (item.get("check") or {}).get("status")
                cites = "".join(f"[{s}]" for s in data.get("sources") or [])
                label = f" ({_CHECKS[check]})" if check in _CHECKS and group is found else ""
                typer.echo(f"  - {data.get('claim', '')} {cites}{label}".rstrip())
    sources = run.get("sources") or []
    if sources:
        typer.secho("\nSources:", bold=True)
        for source in sources:
            seen = "read" if source.get("kind") == "page" else "search result"
            warning = "  (addressed AI agents; ignored)" if source.get("flagged") else ""
            typer.echo(f"  [{source['label']}] {source.get('title') or source['url']} - {source.get('host')}, "
                       f"{source.get('tier')}, {seen}{warning}")
            typer.secho(f"       {source['url']}", dim=True)


def _platform_agent(project: str) -> tuple[LinkState, PlatformAgent]:
    _, state, client = _linked(project)
    return state, PlatformAgent(client, state)


def _platform_brief(project: str) -> None:
    _, agent = _platform_agent(project)
    typer.secho("Preparing your briefing…", dim=True)
    run = _platform_call(agent.briefing)
    printer, shown = _StreamPrinter(), [""]
    outcome = Outcome(_platform_call(lambda: agent.wait(run, on_text=printer, on_activity=printer.activity, shown=shown)), streamed=shown[0])
    _echo_outcome(outcome, printer)
    if outcome.status == "failed":
        raise typer.Exit(1)


MODE_NAMES = {"discuss": "Discuss", "plan": "Plan", "build": "Build", "review": "Review"}
APPROVAL_NAMES = {"manual": "Manual", "accept_edits": "Accept edits", "auto": "Auto"}


def _work_mode(value: str) -> str | None:
    value = value.strip().lower()
    return value if value in WORK_MODES else None


def _approval_mode(value: str) -> str | None:
    value = value.strip().lower().replace("-", "_").replace(" ", "_")
    return value if value in APPROVAL_MODES else None


def _when(iso: str) -> str:
    """A time to come, in this computer's time: "at 14:05" today, else "on 3 Nov at 14:05"."""
    at = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()
    clock = at.strftime("%H:%M")
    return f"at {clock}" if at.date() == datetime.now().astimezone().date() else f"on {at.day} {at.strftime('%b')} at {clock}"


class _ChatSession:
    """One `dotrix chat` on the platform: the conversation, who answers, its work and approval
    modes, and the run to continue after a model limit."""

    def __init__(self, project: str, thread: str | None, *, agent: str, model: str | None, work_mode: str | None,
                 approval_mode: str | None, runtime: str | None) -> None:
        self.project_root = Path(os.path.abspath(registry.resolve(project))).resolve()
        self.state, self.client = _platform_agent(project)
        self.thread, self.agent, self.model, self.runtime = thread, agent, model, runtime
        self.work_mode, self.approval_mode = work_mode, approval_mode
        self.limited: dict | None = None  # the last run, when it stopped at its model's limit
        self.sessions: set[str] = set()  # Kai's sessions from this conversation already named
        self.attached_context: list[str] = []  # /file, /folder, /skills context for the next message

    def prompt(self) -> str:
        return f"{MODE_NAMES[self.work_mode]} >" if self.work_mode else ">"

    def command(self, message: str) -> bool:
        """Handle a slash command; False to quit."""
        name, _, arg = message.partition(" ")
        arg = arg.strip()
        if name in ("/quit", "/exit", "/q"):
            return False
        if name == "/new":
            self.thread, self.limited = None, None
            self.sessions.clear()
            typer.echo("New conversation.")
        elif name == "/agent":
            handle = arg.lower() or "auto"
            if not AGENT_HANDLE.match(handle):
                typer.secho("Use auto or an agent's handle (`dotrix agents` lists them)", fg=typer.colors.RED)
            else:
                self.agent = handle
                typer.echo("Talking to the team." if handle == "auto" else f"Talking to the {handle} agent.")
        elif name == "/mode":
            mode = _work_mode(arg) if arg else None
            if mode is None:
                now = MODE_NAMES[self.work_mode] if self.work_mode else "the conversation's last (else Discuss)"
                typer.echo(f"Mode: {now}. Use /mode discuss, plan, build or review.")
            else:
                self.work_mode = mode
                typer.echo(f"{MODE_NAMES[mode]} mode." + (" Nova can hand an issue to Kai." if mode == "build" else ""))
        elif name == "/approvals":
            mode = _approval_mode(arg) if arg else None
            if mode is None:
                now = APPROVAL_NAMES[self.approval_mode] if self.approval_mode else "your default"
                typer.echo(f"Approvals: {now}. Use /approvals manual, accept-edits or auto.")
            else:
                self.approval_mode = mode
                typer.echo(f"Approvals: {APPROVAL_NAMES[mode]} (the workspace's cap and your own still apply).")
        elif name == "/continue":
            self.continue_run(later=arg.lower() in ("later", "when-reset", "reset"))
        elif name == "/plans":
            self.list_plans()
        elif name == "/build":
            self.build_plan(arg)
        elif name == "/file":
            self.attach_path(arg, want_dir=False)
        elif name == "/folder":
            self.attach_path(arg, want_dir=True)
        elif name == "/skills":
            self.handle_skills(arg)
        elif name == "/compact":
            self.compact_thread(instructions=arg or None)
        elif name == "/model":
            self.switch_model(arg)
        else:
            typer.secho(
                "Commands: /mode NAME, /model [ID], /compact [FOCUS], /file PATH, /folder PATH, "
                "/skills [ID], /approvals NAME, /agent NAME, /plans, /build [VERSION], /continue [later], /new, /quit",
                fg=typer.colors.RED,
            )
        return True

    def compact_thread(self, *, model: str | None = None, instructions: str | None = None) -> None:
        if not self.thread:
            typer.secho("Start a conversation first before compacting.", fg=typer.colors.YELLOW)
            return
        run = _platform_call(lambda: self.client.compact(self.thread, model=model, instructions=instructions))
        self.thread = run["thread_id"]
        if run.get("conversation_model"):
            self.model = run["conversation_model"]
        self.limited = None
        typer.secho(
            f"Compacted conversation{f' onto {self.model}' if model else ''}.",
            fg=typer.colors.GREEN,
        )
        self.follow(run)

    def switch_model(self, raw: str) -> None:
        target = raw.strip()
        if not target:
            typer.echo(f"Model: {self.model or 'default'}. Use /model <provider:model> to switch.")
            return
        if self.thread and target != self.model:
            self.compact_thread(model=target)
        else:
            self.model = target
            typer.echo(f"Model set to {target}.")

    def attach_path(self, raw: str, *, want_dir: bool) -> None:
        if not raw:
            kind = "folder" if want_dir else "file"
            typer.secho(f"Usage: /{kind} <path>", fg=typer.colors.RED)
            return
        candidate = (self.project_root / raw).resolve()
        try:
            rel = candidate.relative_to(self.project_root).as_posix()
        except ValueError:
            typer.secho("Path must stay inside this repository.", fg=typer.colors.RED)
            return
        if want_dir and not candidate.is_dir():
            typer.secho(f"Folder not found: {rel}", fg=typer.colors.RED)
            return
        if not want_dir and not candidate.is_file():
            typer.secho(f"File not found: {rel}", fg=typer.colors.RED)
            return
        label = f"Folder: {rel}/" if want_dir else f"File: {rel}"
        if label not in self.attached_context:
            self.attached_context.append(label)
        typer.echo(f"Attached {label} for your next message.")

    def handle_skills(self, arg: str) -> None:
        if arg.lower() in ("off", "clear"):
            self.attached_context = [c for c in self.attached_context if not c.startswith("Use skill `")]
            typer.echo("Cleared attached skills.")
            return
        if arg:
            entry = f"Use skill `{arg}`"
            if entry not in self.attached_context:
                self.attached_context.append(entry)
            typer.echo(f"Attached skill `{arg}` for your next message.")
            return
        try:
            reg = self.client.client.get(f"/workspaces/{self.state.workspace_id}/skills/registry")
        except PlatformError as exc:
            typer.secho(f"Couldn't load skills: {exc}", fg=typer.colors.RED)
            return
        items = [i for i in (reg.get("items") or []) if i.get("enabled")] if isinstance(reg, dict) else []
        if not items:
            typer.echo("No enabled skills in this workspace.")
            return
        for item in items:
            typer.echo(f"  {item['id']:<40}  {item.get('description', '')}")
        typer.secho("Use /skills <id> to apply a skill on your next message.", dim=True)

    def _plans(self) -> list[dict]:
        """The conversation's saved plans, newest first (none before it has a thread)."""
        if not self.thread:
            return []
        return sorted(self.client.plans(self.thread), key=lambda p: p["version"], reverse=True)

    def list_plans(self) -> None:
        plans = self._plans()
        if not plans:
            typer.secho("No saved plans yet. Plan mode saves one: /mode plan.", dim=True)
            return
        for i, plan in enumerate(plans):
            tasks = len(plan.get("tasks") or [])
            saved = _ago(plan.get("created_at"))
            latest = "  (newest)" if i == 0 else ""
            typer.echo(f"v{plan['version']}  {plan['title']}  {tasks} task{'' if tasks == 1 else 's'}  {saved}{latest}")

    def build_plan(self, arg: str) -> None:
        plans = self._plans()
        if not plans:
            typer.secho("No saved plans yet. Plan mode saves one: /mode plan.", dim=True)
            return
        chosen = plans[0]
        if arg:
            chosen = next((p for p in plans if arg.lstrip("vV") == str(p["version"])), None)
            if chosen is None:
                versions = ", ".join(f"v{p['version']}" for p in plans)
                typer.secho(f"No plan version {arg}. Saved versions: {versions}.", fg=typer.colors.RED)
                return
        self.work_mode = "build"
        typer.echo(f"Build mode. Building plan v{chosen['version']}: {chosen['title']}")
        self.send("Build this plan", plan_id=chosen["id"])

    def send(self, message: str, *, plan_id: str | None = None) -> None:
        if self.attached_context:
            prefix = "\n".join(self.attached_context)
            message = f"{prefix}\n\n{message}"
            self.attached_context.clear()
        if self.work_mode == "build":
            self.sessions |= self._kai_sessions().keys()
        run = self.client.start(
            message,
            self.thread,
            agent=self.agent,
            model=self.model,
            work_mode=self.work_mode,
            approval_mode=self.approval_mode,
            runtime=self.runtime,
            plan_id=plan_id,
        )
        self.thread = run["thread_id"]
        self.follow(run)

    def follow(self, run: dict) -> None:
        """Follow a run here; Ctrl+C stops it and keeps the chat open."""
        typer.secho("(working…)", dim=True)
        printer = _StreamPrinter()
        try:
            outcome = self.client.converse(
                run,
                printer.deciding(_ask_decision),
                on_text=printer,
                on_activity=printer.activity,
                on_thinking=printer.thinking,
                on_note=_note,
            )
        except KeyboardInterrupt:
            printer.finish_line()
            try:
                self.client.stop(run["id"])
                typer.secho("Stopped.", fg=typer.colors.YELLOW)
            except PlatformError as exc:
                typer.secho(f"Couldn't stop the run: {exc}", fg=typer.colors.RED)
            return
        _echo_outcome(outcome, printer)
        self.limited = outcome.run if outcome.run.get("error_kind") == "model_limit" else None
        if self.work_mode == "build" or outcome.run.get("work_mode") == "build":
            self._name_kai_sessions()

    def continue_run(self, *, later: bool) -> None:
        if self.limited is None:
            typer.secho("Nothing to continue: /continue is for a run that stopped at its model's limit.", dim=True)
            return
        run = self.client.continue_run(self.limited["id"], when_reset=later)
        self.limited = None
        if later:
            at = f" {_when(run['resumes_at'])}" if run.get("resumes_at") else ""
            typer.echo(f"It goes on once the limit resets{at}. `dotrix jobs` shows how it's doing.")
            return
        self.follow(run)

    def _kai_sessions(self) -> dict[str, dict]:
        """Kai's coding sessions this conversation started, by id (none when the list can't be read)."""
        if not self.thread:
            return {}
        try:
            sessions = self.client.client.get(f"/workspaces/{self.state.workspace_id}/coding/sessions")
        except PlatformError:
            return {}
        return {s["session_id"]: s for s in sessions if s.get("thread_id") == self.thread}

    def _name_kai_sessions(self) -> None:
        for session_id, session in self._kai_sessions().items():
            if session_id in self.sessions:
                continue
            self.sessions.add(session_id)
            key = session.get("issue_key") or session_id[:8]
            status = CODING_STATUS.get(session.get("status") or "", session.get("status") or "")
            typer.secho(f"Kai is on {key} ({status}): dotrix codes show {key}", fg=typer.colors.CYAN)


def _platform_chat(
    project: str,
    thread: str | None,
    *,
    agent: str = "auto",
    model: str | None = None,
    work_mode: str | None = None,
    approval_mode: str | None = None,
    runtime: str | None = None,
) -> None:
    chat = _ChatSession(project, thread, agent=agent, model=model, work_mode=work_mode, approval_mode=approval_mode,
                        runtime=runtime)
    state = chat.state
    who = f"the {state.project_key} team" if agent == "auto" else f"the {agent} agent on {state.project_key}"
    details = [f"on {model}" if model else "", f"with {runtime}" if runtime else "",
               f"{MODE_NAMES[work_mode]} mode" if work_mode else "",
               f"approvals {APPROVAL_NAMES[approval_mode]}" if approval_mode else ""]
    extra = "".join(f", {d}" for d in details if d)
    typer.echo(
        f"Talking to {who} ({state.project_name}) on the platform{extra}. Changes wait for your approval "
        "unless your approval mode lets them through. /mode, /approvals and /agent change who answers and how; "
        "/plans lists the conversation's saved plans and /build [version] builds one; "
        "/continue goes on after a model limit; /new starts a new conversation; Ctrl+C stops a reply; /quit exits.\n"
    )
    while True:
        try:
            message = typer.prompt(chat.prompt()).strip()
        except (KeyboardInterrupt, EOFError, typer.Abort):
            break
        if not message:
            continue
        try:
            if message.startswith("/"):
                if not chat.command(message):
                    break
                continue
            chat.send(message)
        except (PlatformError, TimeoutError) as exc:
            typer.secho(str(exc), fg=typer.colors.RED)
    if chat.thread:
        typer.secho(f"Continue this conversation with: dotrix chat --thread {chat.thread}", dim=True)


def _follow_run(agent: PlatformAgent, run: dict) -> Outcome:
    """Stream a run here, settling its approvals inline, until it ends or waits on someone else."""
    printer = _StreamPrinter()
    outcome = _platform_call(
        lambda: agent.converse(run, printer.deciding(_ask_decision), on_text=printer, on_activity=printer.activity, on_note=_note)
    )
    _echo_outcome(outcome, printer)
    return outcome


def _platform_start(project: str, start: Callable[[PlatformAgent], dict]) -> None:
    """Start a run with `start` and follow it here (triage, review)."""
    _, agent = _platform_agent(project)
    run = _platform_call(lambda: start(agent))
    typer.secho("(working…)", dim=True)
    outcome = _follow_run(agent, run)
    typer.secho(f"Continue this conversation with: dotrix chat --thread {run['thread_id']}", dim=True)
    if outcome.status == "failed":
        raise typer.Exit(1)


def _platform_run(project: str, instruction: str, background: bool, thread: str | None) -> None:
    _, agent = _platform_agent(project)
    run = _platform_call(lambda: agent.start(instruction, thread))
    if background:
        typer.echo(f"Started run {run['id']} ({run['status']}) on the platform.")
        typer.secho(
            "Check on it with `dotrix jobs`; decide its changes with `dotrix jobs-approve <id>` "
            "or in the web app.",
            dim=True,
        )
        return
    typer.secho("(working…)", dim=True)
    outcome = _follow_run(agent, run)
    typer.secho(f"Continue this conversation with: dotrix chat --thread {run['thread_id']}", dim=True)
    if outcome.status == "failed":
        raise typer.Exit(1)


def _ago(iso: str | None) -> str:
    if not iso:
        return ""
    seconds = max(0, int((datetime.now(UTC) - datetime.fromisoformat(iso.replace("Z", "+00:00"))).total_seconds()))
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if seconds >= size:
            return f"{seconds // size}{unit} ago"
    return "just now"


def _platform_jobs(project: str, limit: int) -> None:
    _, agent = _platform_agent(project)
    runs = _platform_call(lambda: agent.list_runs(limit))
    if not runs:
        typer.echo('No runs yet. Start one with `dotrix run "..."` (add --background to return at once).')
        return
    colours = {"failed": typer.colors.RED, "awaiting_approval": typer.colors.YELLOW, "completed": typer.colors.GREEN}
    for run in runs:
        pending = sum(a["status"] == "pending" for a in run.get("approvals") or [])
        waiting = f" ({pending} change(s) to decide)" if pending else ""
        what = (run.get("title") or run["message"]).splitlines()[0][:70]
        status = typer.style(f"[{run['status']}{waiting}]", fg=colours.get(run["status"]))
        typer.echo(f"{run['id']}  {status}  {what}  {typer.style(_ago(run.get('created_at')), dim=True)}")


def _platform_jobs_approve(project: str, run_id: str, reject: bool, message: str | None, background: bool) -> None:
    _, agent = _platform_agent(project)
    run = _platform_call(lambda: agent.get(run_id))
    pending = [a for a in run.get("approvals") or [] if a["status"] == "pending"]
    if run["status"] != "awaiting_approval" or not pending:
        _fail(f"Run {run_id} isn't waiting for a decision (it's {run['status']}).")
    for index, approval in enumerate(pending, 1):
        target = f" -> {approval['target']}" if approval.get("target") else ""
        typer.secho(f"\n[{index}/{len(pending)}] {approval['tool']}{target}", bold=True)
        _echo_approval(approval)
    decision = ("reject", message) if reject else ("approve", None)
    try:
        run = agent.decide(run, [(approval, decision) for approval in pending])
    except ApprovalNotAllowed as exc:
        _fail(f"Your role can't decide this: {exc}")
    except PlatformError as exc:
        _fail(str(exc))
    verb = "Rejected" if reject else "Approved"
    typer.echo(f"\n{verb} {len(pending)} change(s). Run {run_id} -> {run['status']}")
    if not background:
        _follow_run(agent, run)


# ---------------------------------------------------------------------------
# Platform: sign in, link a repo, mirror .dotrix/, work the issue board
# ---------------------------------------------------------------------------
ApiUrlOpt = typer.Option(None, "--api-url", help="Platform API URL (default $DOTRIX_API_URL or http://127.0.0.1:8000).")
AsAgentOpt = typer.Option(None, "--as", help=f"Act as a coding agent: {', '.join(CODING_AGENTS)}.")


def _platform_call(fn):
    """Run a platform call and turn API errors into a clean message and exit code."""
    try:
        return fn()
    except (PlatformError, ValueError) as exc:
        _fail(str(exc))


def _linked(project: str) -> tuple[ProjectConfig, LinkState, PlatformClient]:
    config = _resolve_project(project)
    state = LinkState.load(config.dotrix_dir)
    if state is None:
        _fail(f"{config.root_dir} isn't linked to the platform. Run `dotrix link --workspace <slug> --project <KEY>`.")
    client = _platform_call(lambda: PlatformClient.signed_in(state.api_url))
    moved_to = _platform_call(lambda: follow_move(client, state, config.dotrix_dir))
    if moved_to:
        typer.secho(f"{state.project_key} moved to the {moved_to} workspace; link updated.", fg=typer.colors.YELLOW, err=True)
    return config, state, client


def _echo_pull(result) -> None:
    typer.echo(f"Pulled revision {result.revision}: {len(result.updated)} updated, {len(result.deleted)} deleted")
    if result.conflicts:
        typer.secho(
            f"  {len(result.conflicts)} file(s) changed locally and on the platform; left as they are:\n    "
            + "\n    ".join(result.conflicts)
            + "\n  The platform is the source of truth: `dotrix pull --force` takes its versions.",
            fg=typer.colors.YELLOW,
        )


@app.command()
def login(
    url: str | None = ApiUrlOpt,
    no_browser: bool = typer.Option(False, "--no-browser", help="Just print the link."),
    as_json: bool = typer.Option(False, "--json", help="A JSON line per step, for a program running this one (no browser)"),
    client_name: str = typer.Option(CLIENT_NAME, "--client-name", hidden=True),
):
    """Sign in to the platform with a one-time code you approve in the browser.
    The token is stored in your OS keychain, never in a file."""
    target = api_url(url)
    client = PlatformClient(target)

    def show(code: str, uri: str, complete: str) -> None:
        if as_json:
            _json_line({"event": "code", "user_code": code, "verification_uri": uri, "verification_uri_complete": complete})
            return
        # The code and the address apart, never one link with the code in it to copy around.
        typer.echo(f"To sign in, open {uri} and enter code:  {code}")
        typer.echo("Waiting for approval…")

    credential = _platform_call(lambda: device_login(client, show=show, open_browser=not (no_browser or as_json),
                                                     client_name=client_name[:100]))
    try:
        KeyringStore().set(target, credential)
    except KeychainUnavailable as exc:
        # Don't leave a token behind that nothing can use.
        if credential.token_id:
            try:
                PlatformClient(target, credential.token).delete(f"/me/tokens/{credential.token_id}")
            except PlatformError:
                pass
        _fail(str(exc))
    me = _platform_call(lambda: PlatformClient(target, credential.token).get("/me"))
    if as_json:
        _json_line({"event": "signed_in", "api_url": target, "email": me["email"]})
        return
    typer.secho(f"Signed in to {target} as {me['email']}", fg=typer.colors.GREEN)


@app.command()
def logout(url: str | None = ApiUrlOpt):
    """Sign out: revoke this machine's token on the platform and remove it from the keychain."""
    target = api_url(url)
    store = KeyringStore()
    credential = store.get(target)
    if credential is None:
        typer.echo(f"Not signed in to {target}.")
        return
    if credential.token_id:
        try:
            PlatformClient(target, credential.token).delete(f"/me/tokens/{credential.token_id}")
        except PlatformError as exc:
            typer.secho(f"Couldn't revoke the token on the server ({exc}); removing it locally.", fg=typer.colors.YELLOW)
    store.delete(target)
    typer.echo(f"Signed out of {target}.")


@app.command()
def whoami(
    url: str | None = ApiUrlOpt,
    as_json: bool = typer.Option(False, "--json", help="As JSON: who, and on which platform"),
):
    """Who you're signed in as, and your workspaces."""
    if as_json:
        target = api_url(url)
        credential = KeyringStore().get(target)
        me = None
        if credential is not None:
            try:
                me = PlatformClient(target, credential.token).get("/me")
            except PlatformError:
                me = None
        _json_line({"api_url": target, "signed_in": me is not None, "email": me and me["email"]})
        return
    client = _platform_call(lambda: PlatformClient.signed_in(url))
    me = _platform_call(lambda: client.get("/me"))
    typer.echo(f"{me['display_name']} <{me['email']}> on {client.url}")
    for ws in _platform_call(lambda: client.get("/workspaces")):
        typer.echo(f"  {ws['slug']:30} {ws['role']:7} {ws['name']}")


@app.command()
def link(
    path: str = typer.Argument(".", help="Repo root to link."),
    workspace: str = typer.Option(..., "--workspace", "-w", help="Workspace slug, name, or ID."),
    project_key: str = typer.Option(..., "--project", "-p", help="Project key, e.g. KUN."),
    url: str | None = ApiUrlOpt,
):
    """Link a repo to a platform project and pull its .dotrix/ (kept out of git)."""
    root = os.path.abspath(path)
    client = _platform_call(lambda: PlatformClient.signed_in(url))
    ws = _platform_call(lambda: find_workspace(client, workspace))
    project = _platform_call(lambda: find_project(client, ws["id"], project_key))
    _link_working_copy(client, ws, project, root)


def _link_working_copy(client: PlatformClient, ws: dict, project: dict, root: str) -> None:
    """Link a local folder to a platform project: config, link state, pull, git protection.
    Changes nothing on the platform."""
    config = ProjectConfig(name=project["name"], description=project["description"], root_dir=root,
                           model=project["model"])
    os.makedirs(config.dotrix_dir, exist_ok=True)
    config.save()  # local engine commands (brief, chat) still work on the mirror
    state = LinkState.load(config.dotrix_dir)
    if state is None or state.project_id != project["id"]:
        state = LinkState(api_url=client.url, workspace_id=ws["id"], project_id=project["id"],
                          project_key=project["key"], project_name=project["name"])
    registry.register(project["name"], root)
    typer.echo(f"Linked {root} to {project['key']} ({project['name']}) in {ws['name']}")
    _echo_pull(_platform_call(lambda: pull(client, state, config.dotrix_dir)))
    _echo_protection(git_protect(root, config.dotrix_dir))


@app.command("pull")
def pull_cmd(
    project: str = ProjectOpt,
    force: bool = typer.Option(False, "--force", help="Overwrite local edits with the platform's versions."),
):
    """Update the local .dotrix/ mirror from the platform (only what changed)."""
    config, state, client = _linked(project)
    _echo_pull(_platform_call(lambda: pull(client, state, config.dotrix_dir, force=force)))
    git_protect(config.root_dir, config.dotrix_dir)


def _issue_row(i: dict) -> str:
    who = i.get("assignee_agent") or ("person" if i.get("assignee_user_id") else "-")
    return f"{i['key']:9} {i['type']:8} {i['status']:11} {i['priority']:7} {who:12} {i['title']}"


def _issue_detail(i: dict) -> str:
    lines = [f"{i['key']}: {i['title']}", f"  {i['type']}, {i['status']}, {i['priority']} priority"
             + (f", parent {i['parent_key']}" if i.get("parent_key") else "")]
    if i.get("depends_on"):
        lines.append(f"  depends on: {', '.join(i['depends_on'])}")
    lines += ["", i.get("description") or "(no description)", "", "Log:"]
    for e in i.get("log", []):
        who = e.get("author_agent") or "person"
        lines.append(f"  {e['created_at'][:16]} {who} {e['kind']}: {e.get('body') or e.get('changes') or ''}")
    return "\n".join(lines)


def _board(project: str, agent: str | None) -> PlatformBoard:
    _, state, client = _linked(project)
    return _platform_call(lambda: PlatformBoard(client, state, agent))


def _emit_issue(issue: dict, as_json: bool) -> None:
    typer.echo(json.dumps(issue, indent=2) if as_json else _issue_detail(issue))


@issue_app.command("list")
def issue_list(
    status: str | None = typer.Option(None, "--status"),
    mine: bool = typer.Option(False, "--mine", help="Assigned to you (or to the --as agent)."),
    ready: bool = typer.Option(False, "--ready", help="Only issues that could start now."),
    agent: str | None = AsAgentOpt,
    as_json: bool = typer.Option(False, "--json"),
    project: str = ProjectOpt,
):
    """Issues by priority (urgent first), then due date."""
    board = _board(project, agent)
    issues = _platform_call(lambda: board.list(status=status, mine=mine, ready=ready))
    if as_json:
        typer.echo(json.dumps(issues, indent=2))
    elif not issues:
        typer.echo("No matching issues.")
    else:
        for i in issues:
            typer.echo(_issue_row(i))


@issue_app.command("show")
def issue_show(key: str, as_json: bool = typer.Option(False, "--json"), project: str = ProjectOpt):
    """One issue with its description, dependencies, and log."""
    board = _board(project, None)
    _emit_issue(_platform_call(lambda: board.get(key)), as_json)


@issue_app.command("next")
def issue_next(agent: str | None = AsAgentOpt, as_json: bool = typer.Option(False, "--json"),
               project: str = ProjectOpt):
    """What to work on: your (or the agent's) in-progress issue first, else the best ready one."""
    board = _board(project, agent)
    _emit_issue(_platform_call(board.next), as_json)


@issue_app.command("claim")
def issue_claim(key: str | None = typer.Argument(None, help="Omit to claim the next ready issue."),
                agent: str | None = AsAgentOpt, as_json: bool = typer.Option(False, "--json"),
                project: str = ProjectOpt):
    """Take a ready issue and start it (in_progress). Two claimers never get the same issue."""
    board = _board(project, agent)
    _emit_issue(_platform_call(lambda: board.claim(key)), as_json)


@issue_app.command("comment")
def issue_comment(key: str, text: str, agent: str | None = AsAgentOpt, project: str = ProjectOpt):
    """Add a comment to an issue's log."""
    board = _board(project, agent)
    _platform_call(lambda: board.comment(key, text))
    typer.echo(f"Commented on {key.upper()}.")


@issue_app.command("block")
def issue_block(key: str, reason: str, agent: str | None = AsAgentOpt, project: str = ProjectOpt):
    """Mark an issue blocked, with why."""
    board = _board(project, agent)
    _platform_call(lambda: board.block(key, reason))
    typer.echo(f"{key.upper()} is blocked.")


@issue_app.command("review")
def issue_review(key: str, summary: str, pr: str | None = typer.Option(None, "--pr", help="Pull request URL."),
                 agent: str | None = AsAgentOpt, project: str = ProjectOpt):
    """Hand an issue back for review: what changed, and how to test it."""
    board = _board(project, agent)
    _platform_call(lambda: board.review(key, summary, pr))
    typer.echo(f"{key.upper()} is ready for review.")


@issue_app.command("done")
def issue_done(key: str, note: str | None = typer.Option(None, "--note"), project: str = ProjectOpt):
    """Close an issue. Only a person can; coding agents stop at review."""
    board = _board(project, None)
    _platform_call(lambda: board.done(key, note))
    typer.echo(f"{key.upper()} is done.")






# ---------------------------------------------------------------------------
# Project setup vs. working copies
# ---------------------------------------------------------------------------
SETUP_ROLES = ("owner", "admin")


def _signed_in(url: str | None) -> PlatformClient:
    try:
        return PlatformClient.signed_in(url)
    except PlatformError as exc:
        _fail(f"{exc}\n(Or use --local to keep this project on this machine only.)")


def _pick_workspace(workspaces: list[dict], purpose: str) -> dict:
    if len(workspaces) == 1:
        return workspaces[0]
    typer.echo(f"Which workspace {purpose}?")
    for i, ws in enumerate(workspaces, 1):
        typer.echo(f"  {i}. {ws['name']} ({ws['slug']}, you're {ws['role']})")
    choice = typer.prompt("Number", type=int, default=1)
    if not 1 <= choice <= len(workspaces):
        _fail("No such workspace.")
    return workspaces[choice - 1]


def _create_project(client: PlatformClient, ws: dict, root: Path, remote: str | None, *, new_repo: bool) -> dict:
    name = typer.prompt("Project name", default=root.name)
    key = typer.prompt("Project key (prefixes issues, e.g. KUN-42)", default=repo_facts.suggest_key(name)).upper()
    description = typer.prompt("One-line description", default="", show_default=False)
    body = {
        "key": key, "name": name, "description": description,
        "source": "new_repo" if new_repo else "existing_repo",
        "repo_url": remote, "readme": repo_facts.read_readme(root),
    }
    project = _platform_call(lambda: client.post(f"/workspaces/{ws['id']}/projects", body))
    typer.secho(f"Set up {project['key']} ({project['name']}) in {ws['name']}.", fg=typer.colors.GREEN)
    return project


def _next_setup_steps() -> None:
    typer.echo(
        "\nNext, as the owner or admin:\n"
        "  dotrix docs-add <files…>          add the project's external docs (PDF, DOCX, …)\n"
        "  dotrix architecture draft         have the Architecture agent draft the overview\n"
        "Teammates then run `dotrix connect` in their own checkout; that never changes the project."
    )


def _platform_connect(path: str, workspace: str | None, project_key: str | None, url: str | None) -> None:
    root = repo_facts.git_root(path)
    if root is None:
        _fail(f"{os.path.abspath(path)} isn't a git repository. For a new project run `dotrix init`.")
    client = _signed_in(url)
    workspaces = _platform_call(lambda: client.get("/workspaces"))
    if workspace:
        workspaces = [_platform_call(lambda: find_workspace(client, workspace))]
    if not workspaces:
        _fail("You aren't in any workspace yet. Create one in the web app, or ask for an invite.")

    if project_key:
        for ws in workspaces:
            try:
                project = find_project(client, ws["id"], project_key)
            except PlatformError:
                continue
            _link_working_copy(client, ws, project, str(root))
            return
        _fail(f"No project {project_key.upper()} in your workspaces.")

    remote = repo_facts.remote_url(root)
    matches = []
    if remote:
        for ws in workspaces:
            found = _platform_call(
                lambda ws=ws: client.get(f"/workspaces/{ws['id']}/projects", params={"repo_url": remote})
            )
            matches += [(ws, project) for project in found]
    if matches:
        if len(matches) == 1:
            ws, project = matches[0]
        else:
            typer.echo(f"Several projects use {remote}:")
            for i, (w, p) in enumerate(matches, 1):
                typer.echo(f"  {i}. {p['key']} ({p['name']}) in {w['name']}")
            choice = typer.prompt("Number", type=int, default=1)
            ws, project = matches[choice - 1]
        typer.echo(f"This repo belongs to {project['key']} ({project['name']}) in {ws['name']}.")
        _link_working_copy(client, ws, project, str(root))
        return

    where = f"uses {remote}" if remote else "is linked to this repo (it has no remote)"
    setup = [ws for ws in workspaces if ws["role"] in SETUP_ROLES]
    if not setup:
        _fail(
            f"No project in your workspaces {where}. Setting up a project is for owners and admins: "
            "ask one to connect this repo first, then run `dotrix connect` again "
            "(or link to an existing project with --project KEY)."
        )
    typer.echo(f"No project {where} yet. As an {setup[0]['role']}, you can set it up now.")
    if not typer.confirm("Set up a new project for this repo?", default=True):
        raise typer.Exit(0)
    ws = _pick_workspace(setup, "should own it")
    project = _create_project(client, ws, root, remote, new_repo=False)
    _link_working_copy(client, ws, project, str(root))
    _next_setup_steps()


def _platform_setup(path: str, workspace: str | None, url: str | None, *, new_repo: bool) -> None:
    folder = Path(path).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    client = _signed_in(url)
    root = repo_facts.git_root(folder)
    workspaces = _platform_call(lambda: client.get("/workspaces"))
    if workspace:
        workspaces = [_platform_call(lambda: find_workspace(client, workspace))]
    setup = [ws for ws in workspaces if ws["role"] in SETUP_ROLES]
    if not setup:
        _fail("Setting up a project is for workspace owners and admins. Ask one to set it up, "
              "then run `dotrix connect` in your checkout.")
    if root is None:
        subprocess.run(["git", "init", "-q", str(folder)], check=True)
        typer.echo(f"Initialized a git repository in {folder}")
        root = folder
    ws = _pick_workspace(setup, "should own it")
    project = _create_project(client, ws, root, repo_facts.remote_url(root), new_repo=new_repo)
    _link_working_copy(client, ws, project, str(root))
    _next_setup_steps()


@architecture_app.command("draft")
def architecture_draft(
    with_repo_summary: bool = typer.Option(
        True, "--repo-summary/--no-repo-summary",
        help="Include a summary of this repo (file layout, package manifests, README; never source code).",
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Send the summary without asking."),
    project: str = ProjectOpt,
):
    """Project setup (owners and admins): have the Architecture agent draft or update
    architecture/overview.md from the project's docs and, optionally, a summary of this repo.
    Run it deliberately: it is never triggered by connecting a repo, and its write waits for
    an owner's or admin's approval here."""
    config, state, client = _linked(project)
    summary = None
    root = repo_facts.git_root(config.root_dir)
    if with_repo_summary and root is not None:
        summary = repo_facts.repo_summary(root)
        preview = summary.splitlines()
        typer.echo(f"Repo summary ({len(summary):,} characters; file layout, manifests, README; no source code):")
        typer.secho("\n".join("  " + line for line in preview[:30]) + ("\n  …" if len(preview) > 30 else ""), dim=True)
        if not yes and not typer.confirm("Send this summary to the platform?", default=True):
            summary = None
    body = {"repo_summary": summary} if summary else {}
    base = f"/workspaces/{state.workspace_id}/projects/{state.project_id}/agent"
    run = _platform_call(lambda: client.post(f"{base}/architecture-draft", body))
    typer.secho("(the Architecture agent is working…)", dim=True)
    agent = PlatformAgent(client, state)
    printer = _StreamPrinter()
    outcome = _platform_call(lambda: agent.converse(run, printer.deciding(_ask_decision), on_text=printer, on_activity=printer.activity, on_note=_note))
    _echo_outcome(outcome, printer)
    if outcome.status == "completed":
        _echo_pull(_platform_call(lambda: pull(client, state, config.dotrix_dir)))


if __name__ == "__main__":
    app()
