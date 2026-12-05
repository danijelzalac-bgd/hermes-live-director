"""Profile engine: specs load, plan is dry-run, apply builds a new
scene collection, restore switches back — all against the mock."""

from __future__ import annotations

import pytest

from conftest import call
from hermes_live_director import engine


def test_bundled_specs_load():
    specs = engine.load_specs()
    assert set(specs) >= {"gaming", "podcast", "sport"}
    for pid, p in specs.items():
        assert p["id"] == pid
        assert p["collection"].startswith("Hermes Live Director")
        assert p["sources"] and p["scenes"]


def test_spec_validation_rejects_unknown_role():
    with pytest.raises(engine.ProfileError):
        engine.validate_spec({
            "id": "bad", "name": "Bad", "collection": "X",
            "sources": {"S": {"role": "neither-text-nor-color"}},
            "scenes": {"Only": [{"source": "S"}]},
        })


def test_resolve_rect_presets():
    assert engine.resolve_rect("top-right")[0] > 0.5
    assert engine.resolve_rect("gore desno") == engine.resolve_rect("top-right")
    assert engine.resolve_rect([0.1, 0.2, 0.3, 0.4]) == (0.1, 0.2, 0.3, 0.4)
    with pytest.raises(engine.ProfileError):
        engine.resolve_rect("mars")


def test_abgr_colors():
    assert engine.abgr("#000000") == 0xFF000000
    assert engine.abgr("#FFFFFF") == 0xFFFFFFFF
    # #RRGGBB -> stored as 0xAABBGGRR
    assert engine.abgr("#FF8800") == 0xFF0088FF
    with pytest.raises(engine.ProfileError):
        engine.abgr("not-a-color")


def test_live_build_list(plugin):
    r = call(plugin, "live_build", action="list")
    assert r["ok"]
    ids = {p["id"] for p in r["profiles"]}
    assert ids == {"gaming", "podcast", "sport"}
    assert r["positions"], "positions should list the preset names"


def test_live_build_plan_then_apply(plugin, mock):
    plan = call(plugin, "live_build", action="plan", profile="gaming")
    assert plan["ok"] and plan["dry_run"]
    assert plan["collection"].startswith("Hermes Live Director - Gaming")
    assert plan["scenes"] and plan["sources"]

    # Nothing should be built yet
    assert plan["collection"] not in mock.state["collections"]

    # Now apply
    out = call(plugin, "live_build", action="apply", plan_id=plan["plan_id"])
    assert out["ok"], out
    assert out["collection"] == plan["collection"]
    assert mock.state["collection"] == plan["collection"]
    assert plan["collection"] in mock.state["collections"]
    # Scenes created inside new collection
    for scene in out["scenes"]:
        assert scene in mock.state["scenes"]


def test_live_build_apply_without_plan_fails(plugin):
    r = call(plugin, "live_build", action="apply", plan_id="no-such-id")
    assert not r["ok"]
    assert r["error"] == "plan_required"


def test_live_build_restore_switches_back(plugin, mock):
    original = mock.state["collection"]
    plan = call(plugin, "live_build", action="plan", profile="podcast")
    call(plugin, "live_build", action="apply", plan_id=plan["plan_id"])
    assert mock.state["collection"] != original

    r = call(plugin, "live_build", action="restore")
    assert r["ok"] and r["changed"]
    assert mock.state["collection"] == original


def test_live_build_refuses_during_stream(plugin, mock):
    plan = call(plugin, "live_build", action="plan", profile="gaming")
    mock.state["stream"] = True   # pretend we are live
    r = call(plugin, "live_build", action="apply", plan_id=plan["plan_id"])
    assert not r["ok"] and r["error"] == "live"


def test_live_build_unknown_profile(plugin):
    r = call(plugin, "live_build", action="plan", profile="tiktok")
    assert not r["ok"] and r["error"] == "unknown_profile"


def test_live_build_variables_affect_plan(plugin):
    a = call(plugin, "live_build", action="plan", profile="gaming",
             variables={"stream_title": "Alice stream"})
    b = call(plugin, "live_build", action="plan", profile="gaming",
             variables={"stream_title": "Bob stream"})
    # Different variables -> different plan ids (SHA of inputs)
    assert a["plan_id"] != b["plan_id"]
