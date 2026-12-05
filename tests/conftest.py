"""Shared pytest fixtures.

Every test runs against the in-memory ``MockSession``: no sockets, no
threads, no OBS Studio.  The real on-the-wire plumbing (WebSocket client,
auth handshake) is exercised by a separate integration test that only runs
when OBS is reachable.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Make the user-facing YAML overrides invisible to tests: they assert on the
# code defaults (Gaming.audio[0].obs_name == "Microphone"), not whatever
# configs/*.yaml currently maps.  Setting this BEFORE the hermes_live_director
# import makes the profile package pick up an empty config dir at module load.
os.environ["HLD_CONFIG_DIR"] = str(Path(tempfile.gettempdir()) / "hld_no_configs_for_tests")

from hermes_live_director.config import Settings  # noqa: E402
from hermes_live_director.obs.mock import MockSession  # noqa: E402
from hermes_live_director.runtime import Runtime  # noqa: E402


class FakeCtx:
    """Minimal Hermes context stand-in for tests."""

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self.tools: dict[str, dict] = {}
        self.commands: dict[str, object] = {}
        self.skills: dict[str, Path] = {}

    def get_config(self, key, default=None):
        return self.config.get(key, default)

    def register_tool(self, name, toolset, schema, handler, **kw):
        self.tools[name] = {"toolset": toolset, "schema": schema, "handler": handler}

    def register_command(self, name, handler, description=""):
        self.commands[name] = handler

    def register_skill(self, name, path):
        self.skills[name] = path


@pytest.fixture
def mock():
    return MockSession()


@pytest.fixture
def tmp_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("HLD_DATA_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def runtime(mock, tmp_data_dir):
    def loader():
        return Settings(password="s3cret", require_human_confirm=False)
    return Runtime(ctx=None, settings_loader=loader, session=mock)


@pytest.fixture
def plugin(runtime, tmp_data_dir):
    """Register the full tool surface against a FakeCtx."""
    import hermes_live_director as pkg
    from hermes_live_director import slash
    from hermes_live_director.tools import build

    ctx = FakeCtx()
    for name, schema, handler in build(runtime):
        ctx.register_tool(name=name, toolset="live_director", schema=schema, handler=handler)
    ctx.register_command(
        "live",
        lambda raw="": slash.handle(runtime, {n: t["handler"] for n, t in ctx.tools.items()}, raw),
    )
    return ctx


def call(ctx, name, **args):
    import json
    return json.loads(ctx.tools[name]["handler"](args))
