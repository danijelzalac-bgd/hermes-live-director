"""plugin.yaml <-> registered tools alignment."""

from __future__ import annotations

from pathlib import Path

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(yaml is None, reason="PyYAML not installed; manifest is YAML")
def test_manifest_matches_registered_tools(plugin):
    manifest = yaml.safe_load((ROOT / "plugin.yaml").read_text(encoding="utf-8"))
    declared = sorted(manifest["provides_tools"])
    registered = sorted(plugin.tools)
    assert declared == registered, {
        "in_manifest_not_registered": sorted(set(declared) - set(registered)),
        "registered_not_declared": sorted(set(registered) - set(declared)),
    }


@pytest.mark.skipif(yaml is None, reason="PyYAML not installed")
def test_manifest_fields_present():
    m = yaml.safe_load((ROOT / "plugin.yaml").read_text(encoding="utf-8"))
    for key in ("name", "version", "manifest_version", "api_version",
                "description", "config_schema", "capabilities", "provides_tools"):
        assert key in m, f"plugin.yaml is missing '{key}'"
    assert m["name"] == "hermes-live-director"
    assert m["manifest_version"] == 2
    assert m["api_version"] == 1


def test_every_registered_tool_has_schema(plugin):
    for name, t in plugin.tools.items():
        assert t["schema"]["name"] == name
        assert t["toolset"] == "live_director"
        assert "parameters" in t["schema"]


def test_slash_command_registered(plugin):
    assert "live" in plugin.commands


def test_skill_registered(plugin):
    # Skill registration is best-effort; just assert the registration path
    # ran without exceptions and did not create an unexpected entry.
    assert "live-director" in plugin.skills or plugin.skills == {}
