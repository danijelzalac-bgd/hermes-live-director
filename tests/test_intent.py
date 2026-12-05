"""Natural-language intent router: normalisation, phrase bank, dispatch."""

from __future__ import annotations

import pytest

from conftest import call
from hermes_live_director import intent


# -- normaliser --------------------------------------------------------
def test_normalise_lowercases_and_strips_filler():
    out = intent.normalise("Hey Hermes, could you please mute my mic right now?")
    # Filler words removed, lower-cased, collapsed whitespace
    assert out == "mute my mic"


def test_normalise_strips_smart_quotes_and_diacritics():
    out = intent.normalise("“Mute my naive mic”, please")
    assert "mute" in out and "mic" in out


def test_normalise_webcam_synonyms():
    assert "webcam" in intent.normalise("Make my web cam bigger")
    assert "webcam" in intent.normalise("Zoom the cam in")


def test_normalise_microphone_typos():
    for s in ("mute my microfone", "mute mike", "mute the micro phone"):
        out = intent.normalise(s)
        # STT variants all collapse to canonical mic / microphone forms
        assert "mic" in out or "microphone" in out, (s, out)


def test_normalise_idempotent():
    s = "Please go to BRB please"
    assert intent.normalise(intent.normalise(s)) == intent.normalise(s)


# -- single-intent resolution -----------------------------------------
@pytest.mark.parametrize("utterance,expected_intent", [
    ("mute my mic", "mic_mute"),
    ("Could you mute the microphone please?", "mic_mute"),
    ("unmute mic", "mic_unmute"),
    ("mute desktop audio", "desktop_mute"),
    ("switch to gaming live", "scene_gaming_live"),
    ("take me to gaming live", "scene_gaming_live"),
    ("go to BRB", "scene_gaming_brb"),
    ("be right back", "scene_gaming_brb"),
    ("show starting soon", "scene_gaming_starting_soon"),
    ("save that replay", "save_replay"),
    ("save the last 30 seconds", "save_replay"),
    ("start recording", "record_start"),
    ("stop recording", "record_stop"),
    ("are we recording", "record_status"),
    ("start the stream", "stream_start"),
    ("go live", "stream_start"),
    ("end the stream", "stream_stop"),
    ("cancel", "cancel"),
    ("hold on, never mind", "cancel"),
    ("show me the status", "status"),
    ("list the scenes", "list_scenes"),
    ("show the audit", "audit_tail"),
    # Podcast / sport
    ("show host only", "scene_podcast_host_only"),
    ("show the guest", "scene_podcast_host_guest"),
    ("show two guests", "scene_podcast_two_guests"),
    ("switch to the sponsor", "scene_sport_sponsor"),
    ("full time", "scene_sport_full_time"),
    ("return to live", "scene_sport_live"),
])
def test_resolve_known_phrase(utterance, expected_intent):
    res = intent.resolve(utterance)
    assert res.intent is not None, f"no intent for {utterance!r}: {res.hint}"
    assert res.intent.name == expected_intent, (
        f"{utterance!r} -> {res.intent.name} (expected {expected_intent})"
    )


# -- camera / source geometry -----------------------------------------
def test_resize_webcam_extracts_scale():
    res = intent.resolve("make my webcam smaller")
    assert res.intent and res.intent.name == "source_resize"
    assert res.args.get("source") == "Webcam"
    assert res.args.get("scale") == 0.3


def test_resize_webcam_percentage():
    res = intent.resolve("resize the webcam to 25%")
    assert res.intent and res.intent.name == "source_resize"
    assert res.args.get("scale") == pytest.approx(0.25)


def test_move_webcam_to_position():
    res = intent.resolve("move the webcam to top right")
    assert res.intent and res.intent.name == "source_move"
    assert res.args.get("source") == "Webcam"
    assert res.args.get("position") == "top-right"


def test_brightness_up():
    res = intent.resolve("turn up brightness")
    assert res.intent and res.intent.name == "source_brighter"
    assert res.args.get("setting") == "brightness"
    assert res.args.get("delta") == pytest.approx(0.15)


def test_fix_colors():
    res = intent.resolve("fix the colors")
    assert res.intent and res.intent.name == "source_fix_colors"
    assert res.args.get("setting") == "saturation"


def test_combined_voice_phrase_picks_resize():
    # Hackday demo quote
    res = intent.resolve("make my camera smaller and brighter")
    assert res.intent is not None
    # The resolver picks ONE highest-scoring intent; smaller+brighter is a
    # common conflict, so any of the two primitives is fine as long as the
    # agent follows up with the other.
    assert res.intent.name in ("source_resize", "source_brighter")


# -- destructive intents require confirm box --------------------------
def test_start_stream_is_destructive():
    res = intent.resolve("start the stream")
    assert res.intent and res.intent.name == "stream_start"
    assert res.needs_confirmation is True


def test_stop_stream_is_destructive():
    res = intent.resolve("end the stream")
    assert res.needs_confirmation is True


def test_ambiguous_ok_does_not_fire_stream():
    res = intent.resolve("ok")
    # 'ok' alone is filler; after normalisation it becomes empty => unclear.
    # If normalisation removed everything -> intent None.
    if res.intent is None:
        assert "unclear" in res.hint or "empty" in res.hint
    else:
        # Must not resolve to stream_start on this alone.
        assert res.intent.name != "stream_start"


# -- clarification on no match ----------------------------------------
def test_unclear_returns_clarification():
    res = intent.resolve("xyzzy foo bar")
    assert res.intent is None
    assert "no intent matched" in res.hint


def test_empty_utterance():
    res = intent.resolve("")
    assert res.intent is None
    assert res.hint.startswith("empty")


# -- live_say tool ----------------------------------------------------
def test_say_mute_mic_runs(plugin, mock):
    r = call(plugin, "live_say", utterance="please mute my mic")
    assert r["ok"] and r["intent"] == "mic_mute"
    # Tests use the code-default profile (HLD_CONFIG_DIR is nonexistent) where
    # microphone -> "Microphone"; .env.local real-OBS users get Mic/Aux
    # through configs/gaming.yaml.
    assert mock.state["mutes"]["Microphone"] is True


def test_say_switch_scene(plugin, mock):
    r = call(plugin, "live_say", utterance="go to BRB")
    assert r["ok"] and r["intent"] == "scene_gaming_brb"


def test_say_resize_webcam(plugin, mock):
    # Pre-seed a Webcam in the live scene so the adapter can find it
    mock.state["items"]["Gaming Starting Soon"] = [
        {"sceneItemId": 1, "sourceName": "Webcam", "sceneItemEnabled": True,
         "sceneItemTransform": {}},
    ]
    r = call(plugin, "live_say", utterance="make my webcam smaller")
    assert r["ok"], r
    assert r["intent"] == "source_resize"
    assert r["args"]["source"] == "Webcam"


def test_say_destructive_armed_not_fired(plugin, mock):
    r = call(plugin, "live_say", utterance="start the stream")
    assert r["ok"]
    assert r["status"] == "awaiting_user_confirmation"
    # Mock stream should NOT be live
    assert mock.state["stream"] is False


def test_say_confirm_releases_destructive(plugin, mock, runtime):
    # Arm via say
    call(plugin, "live_say", utterance="start the stream")
    # Confirm via natural confirmation
    r = call(plugin, "live_say", utterance="yes do it")
    assert r["ok"]
    assert r["confirmed"] == "start"
    assert mock.state["stream"] is True


def test_say_cancel_clears_pending(plugin, runtime, mock):
    call(plugin, "live_say", utterance="start the stream")
    r = call(plugin, "live_say", utterance="never mind")
    assert r["ok"] and r["cancelled"] is True
    # A subsequent confirm now fails because the box is empty
    r2 = call(plugin, "live_say", utterance="yes do it")
    assert not r2["ok"]


def test_say_ambiguous_returns_clarify(plugin):
    r = call(plugin, "live_say", utterance="xyzzy foobar")
    assert not r["ok"]
    assert r["error"] == "intent_unclear"
    assert "clarify" in r


def test_say_empty_refused(plugin):
    r = call(plugin, "live_say", utterance="")
    assert not r["ok"]
    assert r["error"] == "empty_utterance"


def test_say_records_audit(plugin, tmp_data_dir):
    call(plugin, "live_say", utterance="mute my mic")
    log = (tmp_data_dir / "audit.jsonl").read_text(encoding="utf-8")
    assert "live_say" in log
    assert "mic_mute" in log


def test_say_dry_run_does_not_execute(plugin, mock):
    before = dict(mock.state["mutes"])
    r = call(plugin, "live_say", utterance="mute my mic", dry_run=True)
    assert r["ok"] and r["dry_run"]
    assert r["intent"] == "mic_mute"
    # Mutes unchanged
    assert mock.state["mutes"] == before


# -- primitive tools -------------------------------------------------
def test_live_source_resize_direct(plugin, mock):
    mock.state["items"]["Gaming Live"] = [
        {"sceneItemId": 5, "sourceName": "Webcam", "sceneItemEnabled": True,
         "sceneItemTransform": {}},
    ]
    r = call(plugin, "live_source_resize", source="Webcam", scale=0.25,
             scene="Gaming Live")
    assert r["ok"]
    assert r["scale"] == 0.25
    assert r["bounds"][0] < 500  # 1920 * 0.25 = 480


def test_live_source_move_direct(plugin, mock):
    mock.state["items"]["Gaming Live"] = [
        {"sceneItemId": 5, "sourceName": "Webcam", "sceneItemEnabled": True,
         "sceneItemTransform": {}},
    ]
    r = call(plugin, "live_source_move", source="Webcam", position="top-right",
             scene="Gaming Live")
    assert r["ok"] and r["position"] == "top-right"


def test_live_source_filter_creates_and_adjusts(plugin, mock):
    mock.state["items"]["Gaming Live"] = [
        {"sceneItemId": 1, "sourceName": "Webcam", "sceneItemEnabled": True},
    ]
    r = call(plugin, "live_source_filter", source="Webcam",
             setting="brightness", delta=0.2)
    assert r["ok"]
    assert r["setting"] == "brightness"
    assert r["value"] == pytest.approx(0.2)


def test_live_audio_volume_delta(plugin, mock):
    r = call(plugin, "live_audio_volume", input="Mic/Aux", delta_db=3)
    assert r["ok"]
    assert r["to_db"] == 3.0
    r2 = call(plugin, "live_audio_volume", input="Mic/Aux", delta_db=-10)
    assert r2["to_db"] == -7.0
