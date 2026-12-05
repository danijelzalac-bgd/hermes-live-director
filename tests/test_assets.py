"""Asset fetch / extract / inspect / install."""

from __future__ import annotations

import io
import json
import os
import zipfile
from pathlib import Path

import pytest

from conftest import call
from hermes_live_director import assets, templates


# Tiny valid 1x1 PNG
PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d"
    "49444154789c62f8cfc0000000030001000157b45f82dc0000000049454e44ae426082"
)


def _make_zip(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


# -- unit tests on assets module --------------------------------------
def test_fetch_zip_with_license(tmp_data_dir, tmp_path):
    zip_path = tmp_path / "pack.zip"
    zip_path.write_bytes(_make_zip({
        "LICENSE.txt": b"Free for personal use.  Attribution required: credit Hexeum.",
        "starting-soon.png":  PNG_1PX,
        "live-webcam-frame.png": PNG_1PX,
        "logo.png":           PNG_1PX,
        "ending-outro.png":   PNG_1PX,
    }))
    a = assets.fetch(str(zip_path))
    assert a.kind == "zip"
    assert "LICENSE.txt" in a.files
    assert "free_for_personal_use" in a.license_phrases
    assert a.attribution_required is True

    info = assets.inspect(a.id)
    roles = info["suggested_roles"]
    assert "starting-soon.png" in roles.get("starting_overlay", [])
    assert "logo.png" in roles.get("logo", [])
    assert any("live" in f for f in roles.get("live_frame", []))


def test_fetch_refuses_executable(tmp_data_dir, tmp_path):
    exe = tmp_path / "evil.exe"
    exe.write_bytes(b"MZ\x90\x00bogus")
    with pytest.raises(assets.AssetError):
        assets.fetch(str(exe))


def test_zip_slip_refused(tmp_data_dir, tmp_path):
    zip_path = tmp_path / "evil.zip"
    zip_path.write_bytes(_make_zip({"../../../etc/passwd": b"root:x:0"}))
    with pytest.raises(assets.AssetError):
        assets.fetch(str(zip_path))


def test_zip_absolute_path_refused(tmp_data_dir, tmp_path):
    zip_path = tmp_path / "abs.zip"
    zip_path.write_bytes(_make_zip({"/etc/pwned": b"nope"}))
    with pytest.raises(assets.AssetError):
        assets.fetch(str(zip_path))


def test_zip_with_exe_inside_refused(tmp_data_dir, tmp_path):
    zip_path = tmp_path / "with-exe.zip"
    zip_path.write_bytes(_make_zip({
        "LICENSE.txt": b"CC0",
        "logo.png": PNG_1PX,
        "setup.exe": b"MZbogus",
    }))
    with pytest.raises(assets.AssetError):
        assets.fetch(str(zip_path))


def test_single_image_fetch(tmp_data_dir, tmp_path):
    img = tmp_path / "logo.png"
    img.write_bytes(PNG_1PX)
    a = assets.fetch(str(img), license_ack=True)
    assert a.kind == "image"
    assert a.files == ["logo.png"]
    assert a.license_ack and a.license_source == "user_ack"


def test_install_refused_without_license(tmp_data_dir, tmp_path):
    img = tmp_path / "logo.png"
    img.write_bytes(PNG_1PX)
    # No license, no ack
    a = assets.fetch(str(img))
    tpl = templates.import_template("preset/gaming-minimalist")
    templates.customize(tpl.id, channel_name="Alice")
    with pytest.raises(assets.AssetError):
        assets.install(a.id, tpl.id)


def test_install_wires_logo_into_template(tmp_data_dir, tmp_path):
    img = tmp_path / "my-logo.png"
    img.write_bytes(PNG_1PX)
    a = assets.fetch(str(img), license_ack=True)
    tpl = templates.import_template("preset/gaming-minimalist")
    templates.customize(tpl.id, channel_name="Alice")
    r = assets.install(a.id, tpl.id, role="logo")
    assert r["ok"]
    assert r["wired_as"] == "logo_path"
    # The absolute path should point inside plugin-data/assets/<asset_id>
    assert "my-logo.png" in r["absolute_path"]
    # Template now has the logo_path override
    info = templates.analyze(tpl.id)
    assert info["overrides"].get("logo_path") == r["absolute_path"]


def test_install_picks_role_from_filename(tmp_data_dir, tmp_path):
    zip_path = tmp_path / "pack.zip"
    zip_path.write_bytes(_make_zip({
        "LICENSE.txt": b"Free for personal use.",
        "brand-logo.png": PNG_1PX,
        "starting-soon-panel.png": PNG_1PX,
    }))
    a = assets.fetch(str(zip_path))
    tpl = templates.import_template("preset/gaming-minimalist")
    templates.customize(tpl.id, channel_name="Alice")
    # Explicit file override
    r = assets.install(a.id, tpl.id, file="brand-logo.png")
    assert r["role"] == "logo"
    assert r["wired_as"] == "logo_path"


def test_asset_list_shows_entries(tmp_data_dir, tmp_path):
    img = tmp_path / "logo.png"
    img.write_bytes(PNG_1PX)
    assets.fetch(str(img), license_ack=True)
    assert len(assets.list_assets()) >= 1


# -- integration through the tool surface ------------------------------
def test_tool_fetch_and_install_flow(plugin, tmp_data_dir, tmp_path):
    zip_path = tmp_path / "pack.zip"
    zip_path.write_bytes(_make_zip({
        "LICENSE.md": b"Free for personal use.  Credit required.",
        "logo.png": PNG_1PX,
    }))
    r = call(plugin, "live_asset_fetch", source=str(zip_path))
    assert r["ok"] and r["asset_id"].startswith("ast_")
    aid = r["asset_id"]

    # Inspect should expose license text
    r = call(plugin, "live_asset_inspect", asset_id=aid)
    assert "free_for_personal_use" in r["license_phrases"]
    assert r["attribution_required"]

    # Now have a template
    imp = call(plugin, "live_template_import",
               source="preset/gaming-minimalist")
    call(plugin, "live_template_customize",
         template_id=imp["template_id"], channel_name="Alice")

    r = call(plugin, "live_asset_install",
             asset_id=aid, template_id=imp["template_id"], role="logo")
    assert r["ok"] and r["wired_as"] == "logo_path"

    # The template's analyze now shows the logo_path override
    an = call(plugin, "live_template_analyze", template_id=imp["template_id"])
    assert an["overrides"].get("logo_path", "").endswith("logo.png")


def test_tool_fetch_blocks_executable_download(plugin, tmp_data_dir, tmp_path):
    exe = tmp_path / "setup.exe"
    exe.write_bytes(b"MZbogus")
    r = call(plugin, "live_asset_fetch", source=str(exe))
    assert not r["ok"] and r["error"] == "asset_error"


def test_slash_asset_commands(plugin, tmp_data_dir, tmp_path):
    img = tmp_path / "logo.png"
    img.write_bytes(PNG_1PX)
    out = plugin.commands["live"](f"asset fetch {img} ack=true")
    assert "Fetched ast_" in out
    out = plugin.commands["live"]("asset list")
    assert "ast_" in out
