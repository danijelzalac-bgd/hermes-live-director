"""In-memory OBS mock.

A ``MockSession`` implements the same ``call(request_type, data=None,
timeout=None)`` surface as :class:`OBSSession`, so :class:`OBSAdapter` works
against it unchanged.  No sockets, no threads — tests stay deterministic
and fast.

Only the requests the Live Director actually makes are implemented.  A
missing request type raises ``OBSRequestError`` so bugs surface loudly.
"""

from __future__ import annotations

from typing import Any

from .client import OBSConnectionError, OBSRequestError


def _default_state() -> dict:
    return {
        "obs_version": "31.0.0",
        "websocket_version": "5.5.2",
        "platform": "Mock OBS (Windows 11)",
        "auth_required": True,
        # Scenes for every profile so the whole command surface can be
        # exercised against the mock without first running an "apply profile".
        "scenes": [
            # Gaming
            "Gaming Starting Soon", "Gaming Live", "Gaming BRB",
            "Gaming Intermission", "Gaming Replay", "Gaming Fullscreen", "Gaming Ending",
            # Podcast
            "Podcast Starting Soon", "Host Only", "Host and Guest", "Two Guests",
            "Full Layout", "Break", "Outro",
            # Sport
            "Sport Starting Soon", "Sport Live", "Sport Break", "Replay",
            "Full Time", "Sponsor Scene",
        ],
        "current": "Gaming Starting Soon",
        "items": {
            # Stubs — the Live Director does not care about scene contents at
            # the mock level; adapter calls that actually inspect items fetch
            # these lazily.
        },
        "inputs": [
            {"inputName": "Microphone", "inputKind": "wasapi_input_capture"},
            {"inputName": "Mic/Aux", "inputKind": "wasapi_input_capture"},
            {"inputName": "Desktop Audio", "inputKind": "wasapi_output_capture"},
            {"inputName": "Game Audio", "inputKind": "wasapi_output_capture"},
            {"inputName": "Alert Audio", "inputKind": "wasapi_output_capture"},
            {"inputName": "Host Mic", "inputKind": "wasapi_input_capture"},
            {"inputName": "Guest Mic", "inputKind": "wasapi_input_capture"},
            {"inputName": "Music", "inputKind": "wasapi_output_capture"},
            {"inputName": "Commentator Mic", "inputKind": "wasapi_input_capture"},
        ],
        "mutes": {
            "Microphone": False, "Mic/Aux": False, "Desktop Audio": False,
            "Game Audio": False, "Alert Audio": False,
            "Host Mic": False, "Guest Mic": False, "Music": True, "Commentator Mic": False,
        },
        "volumes": {n: 0.0 for n in (
            "Microphone", "Mic/Aux", "Desktop Audio", "Game Audio", "Alert Audio",
            "Host Mic", "Guest Mic", "Music", "Commentator Mic")},
        "stream": False,
        "record": False,
        "record_paused": False,
        "replay_enabled": True,
        "replay": False,
        "replays_saved": 0,
        "fps": 60.0,
        "cpu": 12.0,
        # Scene-collection state so engine can plan + apply
        "collection": "Main",
        "collections": ["Main"],
        "snapshots": {},
        "video": {"baseWidth": 1920, "baseHeight": 1080,
                  "outputWidth": 1920, "outputHeight": 1080,
                  "fpsNumerator": 60, "fpsDenominator": 1},
        "kinds": ["text_gdiplus_v3", "color_source_v3", "dshow_input",
                  "game_capture", "monitor_capture", "browser_source",
                  "image_source", "wasapi_input_capture", "wasapi_output_capture",
                  "av_capture_input_v2", "v4l2_input"],
        "transition": {},
        "devices": {"video_device_id": [{"itemName": "Mock Camera", "itemValue": "cam-0", "itemEnabled": True}]},
    }


class MockSession:
    """Drop-in replacement for :class:`OBSSession` used in tests."""

    def __init__(self, state: dict | None = None):
        self.state = state or _default_state()
        # mirrors OBSSession's public property
        self.auth_required: bool | None = self.state["auth_required"]
        self.websocket_version: str | None = self.state["websocket_version"]
        self.requests: list[tuple[str, dict]] = []
        self.online = True
        self.fail_on: dict[str, tuple[int, str]] = {}  # request_type -> (code, comment)
        self.raise_connection_error: str | None = None  # kind for next call then clears

    # Test knobs -------------------------------------------------------
    def go_offline(self) -> None:
        self.online = False

    def come_back_online(self) -> None:
        self.online = True

    def fail_next(self, request_type: str, code: int = 500, comment: str = "injected") -> None:
        self.fail_on[request_type] = (code, comment)

    # The actual interface used by OBSAdapter --------------------------
    def call(self, request_type: str, data: dict | None = None, timeout: float | None = None) -> dict:
        self.requests.append((request_type, dict(data or {})))
        if self.raise_connection_error:
            kind, self.raise_connection_error = self.raise_connection_error, None
            raise OBSConnectionError(kind, f"mock offline ({kind})", "Bring the mock back online.")
        if not self.online:
            raise OBSConnectionError("closed", "mock is offline", "")
        if request_type in self.fail_on:
            code, comment = self.fail_on.pop(request_type)
            raise OBSRequestError(request_type, code, comment)
        return self._dispatch(request_type, data or {})

    def close(self) -> None:
        self.online = False

    # dispatch ---------------------------------------------------------
    def _dispatch(self, rt: str, d: dict) -> dict:
        s = self.state
        if rt == "GetVersion":
            return {
                "obsVersion": s["obs_version"],
                "obsWebSocketVersion": s["websocket_version"],
                "rpcVersion": 1,
                "platformDescription": s["platform"],
            }
        if rt == "GetSceneList":
            names = s["scenes"]
            n = len(names)
            return {
                "currentProgramSceneName": s["current"],
                "scenes": [
                    {"sceneName": nm, "sceneIndex": n - 1 - i}
                    for i, nm in reversed(list(enumerate(names)))
                ],
            }
        if rt == "SetCurrentProgramScene":
            if d["sceneName"] not in s["scenes"]:
                raise OBSRequestError(rt, 600, "No scene by that name.")
            s["current"] = d["sceneName"]
            return {}
        if rt == "GetSceneItemList":
            if d["sceneName"] not in s["scenes"]:
                raise OBSRequestError(rt, 600, "No scene by that name.")
            # Scenes default to empty; a test can pre-seed s["items"][name].
            return {"sceneItems": s["items"].get(d["sceneName"], [])}
        if rt == "SetSceneItemEnabled":
            items = s["items"].get(d["sceneName"], [])
            for it in items:
                if it["sceneItemId"] == d["sceneItemId"]:
                    it["sceneItemEnabled"] = bool(d["sceneItemEnabled"])
                    return {}
            raise OBSRequestError(rt, 600, "No scene item")
        if rt == "GetInputList":
            return {"inputs": list(s["inputs"])}
        if rt in ("GetInputMute", "SetInputMute", "GetInputVolume", "SetInputVolume"):
            name = d["inputName"]
            if name not in s["mutes"]:
                raise OBSRequestError(rt, 604, "The specified input does not support audio.")
            if rt == "GetInputMute":
                return {"inputMuted": s["mutes"][name]}
            if rt == "SetInputMute":
                s["mutes"][name] = bool(d["inputMuted"])
                return {}
            if rt == "GetInputVolume":
                return {"inputVolumeDb": s["volumes"][name], "inputVolumeMul": 1.0}
            s["volumes"][name] = float(d["inputVolumeDb"])
            return {}
        if rt == "GetStreamStatus":
            return {
                "outputActive": s["stream"], "outputReconnecting": False,
                "outputTimecode": "00:00:00.000",
                "outputSkippedFrames": 0, "outputTotalFrames": 100 if s["stream"] else 0,
                "outputCongestion": 0.0,
            }
        if rt == "StartStream":
            s["stream"] = True
            return {}
        if rt == "StopStream":
            s["stream"] = False
            return {}
        if rt == "GetRecordStatus":
            return {
                "outputActive": s["record"], "outputPaused": s["record_paused"],
                "outputTimecode": "00:00:00.000",
                "outputBytes": 1234 if s["record"] else 0,
            }
        if rt == "StartRecord":
            s["record"] = True
            s["record_paused"] = False
            return {}
        if rt == "StopRecord":
            s["record"] = False
            s["record_paused"] = False
            return {"outputPath": "C:/Videos/mock_recording.mkv"}
        if rt == "PauseRecord":
            s["record_paused"] = True
            return {}
        if rt == "ResumeRecord":
            s["record_paused"] = False
            return {}
        if rt == "GetReplayBufferStatus":
            if not s["replay_enabled"]:
                raise OBSRequestError(rt, 604, "Replay buffer is not enabled.")
            return {"outputActive": s["replay"]}
        if rt == "StartReplayBuffer":
            if not s["replay_enabled"]:
                raise OBSRequestError(rt, 604, "Replay buffer is not enabled.")
            s["replay"] = True
            return {}
        if rt == "StopReplayBuffer":
            s["replay"] = False
            return {}
        if rt == "SaveReplayBuffer":
            if not s["replay"]:
                raise OBSRequestError(rt, 605, "Replay buffer is not running.")
            s["replays_saved"] += 1
            return {}
        if rt == "GetLastReplayBufferReplay":
            return {"savedReplayPath": f"C:/Videos/mock_replay_{s['replays_saved']}.mkv"}
        if rt == "GetStats":
            return {
                "cpuUsage": s["cpu"], "activeFps": s["fps"],
                "renderSkippedFrames": 0, "renderTotalFrames": 1000,
                "outputSkippedFrames": 0, "outputTotalFrames": 1000,
            }

        # --- engine / build support ---
        if rt == "GetInputKindList":
            return {"inputKinds": list(s.get("kinds", []))}
        if rt == "GetVideoSettings":
            return dict(s.get("video", {}))
        if rt == "GetSceneCollectionList":
            return {"currentSceneCollectionName": s.get("collection", "Main"),
                    "sceneCollections": list(s.get("collections", ["Main"]))}
        if rt in ("CreateSceneCollection", "SetCurrentSceneCollection"):
            import copy
            name = d["sceneCollectionName"]
            # Snapshot current
            keys = ("scenes", "current", "items", "inputs", "mutes", "volumes")
            s.setdefault("snapshots", {})[s["collection"]] = copy.deepcopy({k: s[k] for k in keys})
            if rt == "CreateSceneCollection":
                if name in s["collections"]:
                    raise OBSRequestError(rt, 601, "exists")
                s["collections"].append(name)
                s.update(scenes=["Scene"], current="Scene", items={"Scene": []},
                         inputs=[i for i in s["inputs"] if i["inputName"] in s["mutes"]])
            else:
                if name not in s["collections"]:
                    raise OBSRequestError(rt, 600, "no such collection")
                s.update(copy.deepcopy(s["snapshots"][name]))
            s["collection"] = name
            return {}
        if rt == "CreateScene":
            if d["sceneName"] in s["scenes"]:
                raise OBSRequestError(rt, 601, "exists")
            s["scenes"].append(d["sceneName"])
            s["items"][d["sceneName"]] = []
            return {}
        if rt == "RemoveScene":
            if len(s["scenes"]) <= 1:
                raise OBSRequestError(rt, 605, "last scene")
            s["scenes"].remove(d["sceneName"])
            s["items"].pop(d["sceneName"], None)
            return {}
        if rt in ("CreateInput", "CreateSceneItem"):
            scene = d["sceneName"]
            if scene not in s["scenes"]:
                raise OBSRequestError(rt, 600, "no such scene")
            items = s["items"].setdefault(scene, [])
            if rt == "CreateInput":
                if any(i["inputName"] == d["inputName"] for i in s["inputs"]):
                    raise OBSRequestError(rt, 601, "input exists")
                s["inputs"].append({"inputName": d["inputName"],
                                    "inputKind": d["inputKind"]})
            else:
                if not any(i["inputName"] == d["sourceName"] for i in s["inputs"]):
                    raise OBSRequestError(rt, 600, "no such source")
            sid = max([i["sceneItemId"] for i in items] or [0]) + 1
            items.append({"sceneItemId": sid,
                          "sourceName": d.get("inputName") or d["sourceName"],
                          "sceneItemEnabled": d.get("sceneItemEnabled", True)})
            return {"sceneItemId": sid, "inputUuid": "mock-uuid"}
        if rt == "SetSceneItemTransform":
            scene = d["sceneName"]
            for it in s["items"].get(scene, []):
                if it["sceneItemId"] == d["sceneItemId"]:
                    it["transform"] = d["sceneItemTransform"]
                    return {}
            raise OBSRequestError(rt, 600, "no such item")
        if rt == "SetInputSettings":
            return {}
        if rt in ("SetCurrentSceneTransition", "SetCurrentSceneTransitionDuration"):
            s.setdefault("transition", {}).update(d)
            return {}
        if rt == "GetInputPropertiesListPropertyItems":
            return {"propertyItems": s.get("devices", {}).get(d["propertyName"], [])}

        # Source filters (voice intents: brightness / contrast / colors)
        if rt == "GetSourceFilter":
            fs = s.setdefault("filters", {}).get((d["sourceName"], d["filterName"]))
            if fs is None:
                raise OBSRequestError(rt, 600, "No such filter")
            return {"filterSettings": fs.get("settings", {}), "filterKind": fs.get("kind", "color_filter_v2")}
        if rt == "CreateSourceFilter":
            s.setdefault("filters", {})[(d["sourceName"], d["filterName"])] = {
                "kind": d.get("filterKind", "color_filter_v2"),
                "settings": dict(d.get("filterSettings") or {}),
            }
            return {}
        if rt == "SetSourceFilterSettings":
            fs = s.setdefault("filters", {}).setdefault((d["sourceName"], d["filterName"]),
                                                          {"kind": "color_filter_v2", "settings": {}})
            fs["settings"].update(d.get("filterSettings") or {})
            return {}

        raise OBSRequestError(rt, 204, "Unknown request in mock")
