"""Template import / analyze / customize / preview / apply / restore."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import call
from hermes_live_director import templates


# -- unit tests on the templates module --------------------------------
def test_preset_shortcut_lists_missing_fields(tmp_data_dir):
    tpl = templates.import_template("preset/gaming-minimalist")
    assert tpl.id.startswith("tpl_")
    assert tpl.source_kind == "preset"
    assert "channel_name" in tpl.required_fields
    # Nothing applied yet, so missing_fields still contains channel_name
    assert "channel_name" in tpl.missing_fields()


def test_unknown_preset_is_rejected(tmp_data_dir):
    with pytest.raises(templates.TemplateError):
        templates.import_template("preset/does-not-exist")


def test_blocked_executable_url(tmp_data_dir):
    with pytest.raises(templates.TemplateError):
        templates.import_template("https://example.com/setup.exe")


def test_unsupported_scheme(tmp_data_dir):
    with pytest.raises(templates.TemplateError):
        templates.import_template("ftp://example.com/x.html")


def test_local_image_import(tmp_data_dir, tmp_path):
    # Tiny valid PNG (1x1 red pixel)
    png = bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d"
        "49444154789c62f8cfc0000000030001000157b45f82dc0000000049454e44ae426082"
    )
    p = tmp_path / "my-logo.png"
    p.write_bytes(png)
    tpl = templates.import_template(str(p))
    assert tpl.source_kind == "image"
    assert tpl.palette, "palette extracted (even the fallback is non-empty)"
    assert "channel_name" in tpl.required_fields


def test_customize_filters_unknown_keys(tmp_data_dir):
    tpl = templates.import_template("preset/podcast-cozy")
    with pytest.raises(templates.TemplateError):
        templates.customize(tpl.id, not_a_real_field="hi")


def test_customize_normalises_position(tmp_data_dir):
    tpl = templates.import_template("preset/gaming-minimalist")
    info = templates.customize(tpl.id, channel_name="Alice",
                                webcam_position="gore desno")
    assert info["overrides"]["webcam_position"] == "top-right"


def test_missing_fields_shrink_after_customize(tmp_data_dir):
    tpl = templates.import_template("preset/gaming-minimalist")
    assert "channel_name" in tpl.missing_fields()
    info = templates.customize(tpl.id, channel_name="Alice")
    assert "channel_name" not in info["missing_fields"]


def test_to_profile_spec_refuses_when_missing(tmp_data_dir):
    tpl = templates.import_template("preset/gaming-minimalist")
    with pytest.raises(templates.TemplateError):
        templates.to_profile_spec(tpl.id)


def test_to_profile_spec_builds_full_profile(tmp_data_dir):
    tpl = templates.import_template("preset/gaming-minimalist")
    templates.customize(tpl.id, channel_name="Alice",
                        discord_url="https://discord.gg/alice",
                        colors={"background": "#000000", "accent": "#D4AF37"},
                        webcam_position="top-right",
                        starting_text="Starting soon",
                        ending_text="Thanks")
    spec = templates.to_profile_spec(tpl.id)
    assert spec["collection"].startswith("Hermes Live Director - Alice Template")
    assert "Background" in spec["sources"]
    assert "Discord URL" in spec["sources"]
    assert spec["scenes"], "scene list must be non-empty"


def test_license_notice_set(tmp_data_dir):
    tpl = templates.import_template("preset/sport-broadcast")
    assert "original" in (tpl.license_notice or "").lower()


# -- integration tests through the tool surface ------------------------
def test_live_template_import_tool(plugin, tmp_data_dir):
    r = call(plugin, "live_template_import", source="preset/gaming-minimalist")
    assert r["ok"] and r["template_id"].startswith("tpl_")
    assert "channel_name" in r["missing_fields"]


def test_live_template_analyze_requires_id(plugin, tmp_data_dir):
    r = call(plugin, "live_template_analyze")
    assert not r["ok"]


def test_customize_then_preview_then_apply(plugin, mock, tmp_data_dir):
    imp = call(plugin, "live_template_import",
               source="preset/gaming-minimalist")
    tid = imp["template_id"]

    # Customize requires channel_name only
    call(plugin, "live_template_customize",
         template_id=tid, channel_name="Alice",
         discord_url="https://discord.gg/alice",
         webcam_position="top-right",
         starting_text="Starting soon")

    # Preview is dry-run
    pv = call(plugin, "live_template_preview", template_id=tid)
    assert pv["ok"] and pv["dry_run"] and pv["plan_id"]

    original = mock.state["collection"]
    # Apply
    ap = call(plugin, "live_template_apply", plan_id=pv["plan_id"])
    assert ap["ok"], ap
    assert mock.state["collection"] != original
    assert mock.state["collection"] == ap["collection"]

    # Restore
    rs = call(plugin, "live_template_restore")
    assert rs["ok"] and rs["changed"]
    assert mock.state["collection"] == original


def test_apply_without_preview_fails(plugin, tmp_data_dir):
    r = call(plugin, "live_template_apply", plan_id="nope")
    assert not r["ok"] and r["error"] == "plan_required"


def test_preview_blocked_by_missing_field(plugin, tmp_data_dir):
    imp = call(plugin, "live_template_import",
               source="preset/gaming-minimalist")
    r = call(plugin, "live_template_preview", template_id=imp["template_id"])
    assert not r["ok"]
    assert "channel_name" in (r.get("missing_fields") or [])


def test_apply_refused_while_live(plugin, mock, tmp_data_dir):
    imp = call(plugin, "live_template_import",
               source="preset/gaming-minimalist")
    call(plugin, "live_template_customize",
         template_id=imp["template_id"], channel_name="Alice")
    pv = call(plugin, "live_template_preview",
              template_id=imp["template_id"])
    mock.state["stream"] = True
    r = call(plugin, "live_template_apply", plan_id=pv["plan_id"])
    assert not r["ok"] and r["error"] == "live"
    mock.state["stream"] = False


def test_slash_template_import_and_apply(plugin, tmp_data_dir):
    # slash command happy path
    out = plugin.commands["live"]("template import preset/gaming-minimalist")
    assert "tpl_" in out
    # Parse the id for next steps
    tid = [w for w in out.split() if w.startswith("tpl_")][0]
    out = plugin.commands["live"](f"template customize {tid} channel_name=Alice")
    assert "Updated" in out
    out = plugin.commands["live"](f"template preview {tid}")
    assert "PREVIEW" in out
