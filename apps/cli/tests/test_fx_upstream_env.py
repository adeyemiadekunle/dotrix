"""Tests for KUNL_LOCAL_FX_UPSTREAM_BIN / DOTRIX_LOCAL_FX_UPSTREAM_BIN resolution."""
from __future__ import annotations

from dotrix_cli.fx_upstream import candidate_binary


def test_candidate_binary_prefers_kunl_env_with_dotrix_fallback() -> None:
    assert candidate_binary({}) is None
    assert candidate_binary({"DOTRIX_LOCAL_FX_UPSTREAM_BIN": "/opt/dotrix/fx"}) == "/opt/dotrix/fx"
    assert (
        candidate_binary({
            "KUNL_LOCAL_FX_UPSTREAM_BIN": "/opt/kunl/fx",
            "DOTRIX_LOCAL_FX_UPSTREAM_BIN": "/opt/dotrix/fx",
        })
        == "/opt/kunl/fx"
    )
