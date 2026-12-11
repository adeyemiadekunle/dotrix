import http.server
import json
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest


@pytest.mark.skipif(
    sys.platform not in {"darwin", "linux"} or not os.environ.get("DOTRIX_TEST_UPSTREAM_FX"),
    reason="requires a working local OS sandbox and a pinned official fx executable",
)
def test_upstream_local_code_edits_executes_resumes_and_stops():
    operations = [
        ("repo_read", {"path": "README.md"}),
        ("repo_patch", {"path": "README.md", "content": "updated\n"}),
        ("repo_exec", {}),
        ("repo_exec", {"command": "printf 'fixture-diagnostic' >&2; exit 1"}),
        None,
        None,
        ("repo_exec", {"command": "touch running.txt; sleep 15; touch escaped.txt"}),
    ]
    requests = []

    class Provider(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            call = operations[len(requests) - 1]
            finish = "stop"
            delta = {"role": "assistant", "content": "completed"}
            if call is not None:
                suffix, args = call
                name = next(t["function"]["name"] for t in body["tools"] if t["function"]["name"].endswith(suffix))
                delta = {"role": "assistant", "tool_calls": [{
                    "index": 0, "id": f"call-{len(requests)}", "type": "function",
                    "function": {"name": name, "arguments": json.dumps(args)},
                }]}
                finish = "tool_calls"
            base = {"id": "fixture", "object": "chat.completion.chunk", "created": 1, "model": "fixture"}
            data = "".join(
                f"data: {json.dumps(dict(base, choices=[dict(index=0, delta=part, finish_reason=reason)]))}\n\n"
                for part, reason in ((delta, None), ({}, finish))
            ) + "data: [DONE]\n\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(data.encode())

    with tempfile.TemporaryDirectory() as temp, http.server.ThreadingHTTPServer(("127.0.0.1", 0), Provider) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        root = Path(temp)
        outside_worktree = root / "outside.txt"
        outside_worktree.write_text("private fixture")
        operations[2] = ("repo_exec", {
            "command": f"test ! -r {shlex.quote(str(outside_worktree))} && "
                       "test -z \"$FIXTURE_KEY\" && printf 'sandbox-shell\\n' > result.txt",
        })
        repo = root / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        (repo / "README.md").write_text("initial\n")
        (repo / "AGENTS.md").write_text("REPOSITORY_CONFIG_SENTINEL")
        profile = root / "profile"
        (profile / ".fx").mkdir(parents=True)
        settings = {
            "provider": "custom",
            "models": {"custom": "fixture"},
            "providers": {"custom": {
                "protocol": "openai-chat-completions",
                "base_url": f"http://127.0.0.1:{server.server_port}/v1",
                "auth": {"type": "bearer", "env": "FIXTURE_KEY"},
            }},
        }
        (profile / ".fx/settings.json").write_text(json.dumps(settings))
        binary = os.environ["DOTRIX_TEST_UPSTREAM_FX"]
        standalone = os.environ.get("DOTRIX_TEST_STANDALONE_CLI")
        driver = [standalone, "_local-fx"] if standalone else [sys.executable, "-m", "dotrix_cli.fx_local"]
        argv = [*driver, "--profile", str(profile), "--upstream-bin", binary]
        env = dict(os.environ, FIXTURE_KEY="fake-test-key")
        first = subprocess.run(argv, cwd=repo, env=env, input="Make the changes", capture_output=True, text=True, timeout=30)
        assert first.returncode == 0, (first.stdout, first.stderr)
        assert (repo / "README.md").read_text() == "updated\n"
        assert (repo / "result.txt").read_text() == "sandbox-shell\n"
        (profile / ".fx/settings.json").write_text(json.dumps(settings))
        resumed = subprocess.run(argv + ["--resume"], cwd=repo, env=env, input="Next turn", capture_output=True, text=True, timeout=30)
        assert resumed.returncode == 0, (resumed.stdout, resumed.stderr)
        assert "Make the changes" in json.dumps(requests[-1])
        assert "REPOSITORY_CONFIG_SENTINEL" not in json.dumps(requests)
        assert "fixture-diagnostic" in json.dumps(requests[4])

        (profile / ".fx/settings.json").write_text(json.dumps(settings))
        process = subprocess.Popen(
            argv + ["--resume"], cwd=repo, env=env, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True,
        )
        process.stdin.write("Start a long command")
        process.stdin.close()
        for _ in range(200):
            if (repo / "running.txt").exists():
                break
            time.sleep(0.02)
        else:
            process.kill()
            raise AssertionError("sandboxed command did not start")
        process.send_signal(signal.SIGINT)
        assert process.wait(timeout=5) == 0
        assert '"stopReason": "cancelled"' in process.stdout.read()
        assert not (repo / "escaped.txt").exists()
