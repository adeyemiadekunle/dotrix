"""Sandbox MCP server configurations (browser and research) shared across engines."""
from __future__ import annotations

from typing import Any

BROWSER_SERVER = "browser"
BROWSER_OUTPUT = "/tmp/playwright"
_BROWSER_ARGS = [
    "--headless",
    "--isolated",
    "--ignore-roots",
    "--browser",
    "chromium",
    "--no-sandbox",
    "--output-dir",
    BROWSER_OUTPUT,
]
BROWSER_MCP = {
    "mcpServers": {
        BROWSER_SERVER: {
            "command": "sh",
            "args": [
                "-c",
                f"mkdir -p {BROWSER_OUTPUT} && cd {BROWSER_OUTPUT} && "
                'export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-/opt/ms-playwright}" && '
                f"exec playwright-mcp {' '.join(_BROWSER_ARGS)}",
            ],
        }
    }
}
AGENT_BROWSER_MCP = {
    "mcpServers": {
        BROWSER_SERVER: {
            "command": "node",
            "args": ["/opt/dotrix/agent-browser-mcp.mjs", "--output-dir", BROWSER_OUTPUT],
        }
    }
}
MCP_CHECK = "/opt/dotrix/mcp-check.mjs"
RESEARCH_MCP = "/opt/dotrix/research-mcp.mjs"

BROWSER_RULE = """\
- You have a headless browser (the `browser` tools). When the change shows in a web page, start
  the app's dev server on localhost. Use a managed shell session if available and keep its session
  ID. Otherwise, start the server in the background and note its process ID (for example
  `python3 -m http.server 8080 >/tmp/server.log 2>&1 & echo $! >/tmp/server.pid` for static files,
  or the project's dev script), open it, check the change works, and take a screenshot of it: the
  browser saves screenshots in /tmp/playwright, never in the repository, and the person sees them.
  Read `browser_snapshot` for current element targets before clicking or typing; navigation may
  return a snapshot file link rather than the element list. Read relative snapshot paths under
  /tmp/playwright. For a screenshot, call `browser_take_screenshot` with a PNG filename such as
  `proof.png`. In Code Mode, call `await tools.browser.browser_take_screenshot({filename: "proof.png", type: "png"})`.
  When you're done, stop the managed shell session or kill the background process by its PID.
  The browser is for pages served inside the sandbox.
- If the browser tools are in your Code Mode catalog, call them through `execute`, for example
  `await tools.browser.browser_navigate({url: "http://localhost:8080"})`. Keep the results you need.
"""


def browser_mcp(engine: str = "playwright") -> dict[str, Any]:
    """Return the sandbox MCP server configuration for the configured browser engine."""
    return AGENT_BROWSER_MCP if engine == "agent-browser" else BROWSER_MCP


def coding_mcp(browser: bool, browser_engine: str, research: tuple[str, bool] | None) -> dict[str, Any]:
    """Build the headless MCP server map injected into the coding engine command."""
    servers = dict(browser_mcp(browser_engine)["mcpServers"]) if browser else {}
    if research is not None:
        session, search = research
        servers["research"] = {"command": "node", "args": [RESEARCH_MCP, "serve", session, "search" if search else "fetch"]}
    return {"mcpServers": servers}
