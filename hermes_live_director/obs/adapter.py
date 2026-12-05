"""High-level OBS operations used by the Live Director profile commands.

Every method:
  * is idempotent where OBS semantics allow it;
  * returns a small dict with ``ok`` and either the before/after state or a
    machine-readable ``error`` kind;
  * accepts ``dry_run`` and, when True, only reports what it would do.

The adapter never raises for OBS-level failures that the profile commands
can recover from (``OBSRequestError``) — it turns them into a structured
error dict.  Connection errors still propagate so the runtime layer can
offer a reconnect.
"""

from __future__ import annotations

import time
from typing import Any

from .client import OBSConnectionError, OBSRequestError, OBSSession


class OBSAdapter:
    def __init__(self, session: OBSSession):
        self.session = session

    # -- read helpers ----------------------------------------------------
    def status(self) -> dict:
        try:
            ver = self.session.call("GetVersion")
        except OBSConnectionError as e:
            return {"ok": False, "error": e.kind, "message": e.message, "hint": e.hint}
        scenes = self.session.call("GetSceneList")
        stream = self.session.call("GetStreamStatus")
        rec = self.session.call("GetRecordStatus")
        try:
            replay = self.session.call("GetReplayBufferStatus")
            replay_info: dict[str, Any] = {"available": True, "active": replay.get("outputActive")}
        except OBSRequestError:
            replay_info = {"available": False, "active": False}
        stats = self.session.call("GetStats")
        ot = stream.get("outputTotalFrames") or 0
        osk = stream.get("outputSkippedFrames") or 0
        rt = stats.get("renderTotalFrames") or 0
        rsk = stats.get("renderSkippedFrames") or 0
        names = [s["sceneName"] for s in sorted(
            scenes.get("scenes", []), key=lambda s: s.get("sceneIndex", 0), reverse=True)]
        return {
            "ok": True,
            "obs": {
                "version": ver.get("obsVersion"),
                "websocket": ver.get("obsWebSocketVersion"),
                "platform": ver.get("platformDescription"),
                "password_protected": self.session.auth_required,
            },
            "scenes": names,
            "live_scene": scenes.get("currentProgramSceneName"),
            "streaming": {
                "active": bool(stream.get("outputActive")),
                "reconnecting": bool(stream.get("outputReconnecting")),
                "timecode": stream.get("outputTimecode"),
                "dropped_frames": osk,
                "total_frames": ot,
                "dropped_frames_pct": round(100 * osk / ot, 2) if ot else 0.0,
                "bitrate_kbps": stream.get("outputBytes") and None,  # not in protocol directly
            },
            "recording": {
                "active": bool(rec.get("outputActive")),
                "paused": bool(rec.get("outputPaused")),
                "timecode": rec.get("outputTimecode"),
            },
            "replay_buffer": replay_info,
            "performance": {
                "cpu_pct": round(stats.get("cpuUsage") or 0, 1),
                "fps": round(stats.get("activeFps") or 0, 1),
                "render_skipped_pct": round(100 * rsk / rt, 2) if rt else 0.0,
            },
        }

    def scenes(self) -> tuple[list[str], str | None]:
        data = self.session.call("GetSceneList")
        scenes = sorted(data.get("scenes", []), key=lambda s: s.get("sceneIndex", 0), reverse=True)
        return [s["sceneName"] for s in scenes], data.get("currentProgramSceneName")

    def inputs(self) -> list[dict]:
        return self.session.call("GetInputList").get("inputs", [])

    # -- scene control ---------------------------------------------------
    def switch_scene(self, scene: str, dry_run: bool = False) -> dict:
        names, current = self.scenes()
        if scene not in names:
            return {"ok": False, "error": "scene_not_found", "scene": scene, "available": names}
        if scene == current:
            return {"ok": True, "changed": False, "live_scene": current}
        if dry_run:
            return {"ok": True, "dry_run": True, "would": {"request": "SetCurrentProgramScene",
                                                            "from": current, "to": scene}}
        self.session.call("SetCurrentProgramScene", {"sceneName": scene})
        return {"ok": True, "changed": True, "previous": current, "live_scene": scene}

    # -- stream / record / replay ---------------------------------------
    def start_stream(self, dry_run: bool = False) -> dict:
        try:
            st = self.session.call("GetStreamStatus")
        except OBSConnectionError as e:
            return {"ok": False, "error": e.kind, "message": e.message, "hint": e.hint}
        if st.get("outputActive"):
            return {"ok": True, "already_live": True}
        if dry_run:
            return {"ok": True, "dry_run": True, "would": {"request": "StartStream"}}
        self.session.call("StartStream")
        for _ in range(20):
            time.sleep(0.25)
            if self.session.call("GetStreamStatus").get("outputActive"):
                return {"ok": True, "live": True}
        return {"ok": False, "error": "not_active_after_5s",
                "hint": "Check OBS: stream key or server may be wrong."}

    def stop_stream(self, dry_run: bool = False) -> dict:
        st = self.session.call("GetStreamStatus")
        if not st.get("outputActive"):
            return {"ok": True, "already_stopped": True}
        if dry_run:
            return {"ok": True, "dry_run": True, "would": {"request": "StopStream"}}
        self.session.call("StopStream")
        return {"ok": True, "stopped": True}

    def start_record(self, dry_run: bool = False) -> dict:
        st = self.session.call("GetRecordStatus")
        if st.get("outputActive"):
            return {"ok": True, "already_recording": True}
        if dry_run:
            return {"ok": True, "dry_run": True, "would": {"request": "StartRecord"}}
        self.session.call("StartRecord")
        return {"ok": True, "recording": True}

    def stop_record(self, dry_run: bool = False) -> dict:
        st = self.session.call("GetRecordStatus")
        if not st.get("outputActive"):
            return {"ok": True, "already_stopped": True}
        if dry_run:
            return {"ok": True, "dry_run": True, "would": {"request": "StopRecord"}}
        res = self.session.call("StopRecord")
        return {"ok": True, "stopped": True, "file": res.get("outputPath")}

    def pause_record(self, dry_run: bool = False) -> dict:
        st = self.session.call("GetRecordStatus")
        if not st.get("outputActive"):
            return {"ok": False, "error": "not_recording"}
        if st.get("outputPaused"):
            return {"ok": True, "already_paused": True}
        if dry_run:
            return {"ok": True, "dry_run": True, "would": {"request": "PauseRecord"}}
        try:
            self.session.call("PauseRecord")
        except OBSRequestError as e:
            return {"ok": False, "error": "pause_unsupported", "message": e.comment}
        return {"ok": True, "paused": True}

    def resume_record(self, dry_run: bool = False) -> dict:
        st = self.session.call("GetRecordStatus")
        if not st.get("outputPaused"):
            return {"ok": True, "already_running": True}
        if dry_run:
            return {"ok": True, "dry_run": True, "would": {"request": "ResumeRecord"}}
        try:
            self.session.call("ResumeRecord")
        except OBSRequestError as e:
            return {"ok": False, "error": "resume_unsupported", "message": e.comment}
        return {"ok": True, "resumed": True}

    def start_replay_buffer(self, dry_run: bool = False) -> dict:
        try:
            st = self.session.call("GetReplayBufferStatus")
        except OBSRequestError:
            return {"ok": False, "error": "replay_disabled",
                    "hint": "OBS → Settings → Output → Replay Buffer → Enable, then retry."}
        if st.get("outputActive"):
            return {"ok": True, "already_running": True}
        if dry_run:
            return {"ok": True, "dry_run": True, "would": {"request": "StartReplayBuffer"}}
        self.session.call("StartReplayBuffer")
        # Give OBS a moment to actually start the buffer before we claim it.
        for _ in range(10):
            time.sleep(0.3)
            try:
                if self.session.call("GetReplayBufferStatus").get("outputActive"):
                    break
            except OBSRequestError:
                break
        return {"ok": True, "running": True}

    def save_replay(self, dry_run: bool = False) -> dict:
        try:
            st = self.session.call("GetReplayBufferStatus")
        except OBSRequestError:
            return {"ok": False, "error": "replay_disabled",
                    "hint": "OBS → Settings → Output → Replay Buffer → Enable, then retry."}
        # OBS can take a couple of seconds to flip outputActive=True after a
        # fresh StartReplayBuffer; poll briefly before giving up so a
        # "start then save" sequence doesn't race.
        if not st.get("outputActive"):
            for _ in range(10):
                time.sleep(0.3)
                try:
                    st = self.session.call("GetReplayBufferStatus")
                except OBSRequestError:
                    break
                if st.get("outputActive"):
                    break
        if not st.get("outputActive"):
            return {"ok": False, "error": "replay_not_running",
                    "hint": "Start the Replay Buffer first (action 'start')."}
        if dry_run:
            return {"ok": True, "dry_run": True, "would": {"request": "SaveReplayBuffer"}}
        self.session.call("SaveReplayBuffer")
        # GetLastReplayBufferReplay reflects the previous save; give OBS a
        # moment to update it before reading back the path.
        time.sleep(0.5)
        try:
            res = self.session.call("GetLastReplayBufferReplay")
            return {"ok": True, "saved": True, "file": res.get("savedReplayPath")}
        except OBSRequestError:
            return {"ok": True, "saved": True}

    # -- audio -----------------------------------------------------------
    def list_audio(self) -> list[dict]:
        out = []
        for inp in self.inputs():
            try:
                muted = self.session.call("GetInputMute", {"inputName": inp["inputName"]}).get("inputMuted")
            except OBSRequestError:
                continue
            vol = self.session.call("GetInputVolume", {"inputName": inp["inputName"]})
            out.append({
                "name": inp["inputName"],
                "kind": inp.get("inputKind"),
                "muted": bool(muted),
                "volume_db": round(vol.get("inputVolumeDb", 0), 1),
            })
        return out

    def set_mute(self, name: str, muted: bool, dry_run: bool = False) -> dict:
        try:
            cur = self.session.call("GetInputMute", {"inputName": name}).get("inputMuted")
        except OBSRequestError as e:
            return {"ok": False, "error": "audio_not_found", "source": name, "message": e.comment}
        if bool(cur) == bool(muted):
            return {"ok": True, "source": name, "muted": bool(cur), "changed": False}
        if dry_run:
            return {"ok": True, "dry_run": True, "would": {"request": "SetInputMute",
                                                            "source": name, "from": bool(cur), "to": bool(muted)}}
        self.session.call("SetInputMute", {"inputName": name, "inputMuted": bool(muted)})
        return {"ok": True, "source": name, "muted": bool(muted), "changed": True}

    def toggle_mute(self, name: str, dry_run: bool = False) -> dict:
        try:
            cur = self.session.call("GetInputMute", {"inputName": name}).get("inputMuted")
        except OBSRequestError as e:
            return {"ok": False, "error": "audio_not_found", "source": name, "message": e.comment}
        return self.set_mute(name, not bool(cur), dry_run=dry_run)

    # -- source geometry + filters (used by voice intents) ---------------
    _POSITIONS = {
        "fill":         (0.0,  0.0,  1.0, 1.0),
        "top-left":     (0.02, 0.03, 0.25, 0.25),
        "top-right":    (0.73, 0.03, 0.25, 0.25),
        "bottom-left":  (0.02, 0.72, 0.25, 0.25),
        "bottom-right": (0.73, 0.72, 0.25, 0.25),
        "center":       (0.2,  0.2,  0.6,  0.6),
    }
    _ALIGN_TOP_LEFT = 5

    def _video_wh(self) -> tuple[int, int]:
        v = self.session.call("GetVideoSettings")
        return int(v.get("baseWidth", 1920)), int(v.get("baseHeight", 1080))

    def _find_item(self, source: str, scene: str | None = None) -> tuple[str, dict] | None:
        scenes_list, current = self.scenes()
        target_scenes = [scene] if scene else [current, *[s for s in scenes_list if s != current]]
        for sc in target_scenes:
            if not sc:
                continue
            try:
                items = self.session.call("GetSceneItemList", {"sceneName": sc}).get("sceneItems", [])
            except OBSRequestError:
                continue
            for it in items:
                if it.get("sourceName", "").casefold() == source.casefold():
                    return sc, it
        return None

    def resize_source(self, source: str, scale: float | None = None,
                      scene: str | None = None, dry_run: bool = False) -> dict:
        found = self._find_item(source, scene)
        if not found:
            return {"ok": False, "error": "source_not_in_scene",
                    "source": source, "hint": "Name the scene explicitly."}
        scene_name, item = found
        W, H = self._video_wh()
        if scale is None:
            scale = 0.3
        scale = max(0.05, min(1.0, float(scale)))
        new_w, new_h = int(W * scale), int(H * scale)
        xform = {"boundsType": "OBS_BOUNDS_SCALE_INNER", "boundsAlignment": 0,
                 "boundsWidth": new_w, "boundsHeight": new_h,
                 "alignment": self._ALIGN_TOP_LEFT,
                 "positionX": item.get("sceneItemTransform", {}).get("positionX", 20),
                 "positionY": item.get("sceneItemTransform", {}).get("positionY", 20)}
        if dry_run:
            return {"ok": True, "dry_run": True, "would": {
                "scene": scene_name, "source": source, "scale": scale,
                "bounds": (new_w, new_h)}}
        self.session.call("SetSceneItemTransform",
                           {"sceneName": scene_name, "sceneItemId": item["sceneItemId"],
                            "sceneItemTransform": xform})
        return {"ok": True, "scene": scene_name, "source": source,
                "scale": scale, "bounds": [new_w, new_h]}

    def move_source(self, source: str, position: str,
                    scene: str | None = None, dry_run: bool = False) -> dict:
        found = self._find_item(source, scene)
        if not found:
            return {"ok": False, "error": "source_not_in_scene", "source": source}
        scene_name, item = found
        pos = position.strip().lower().replace(" ", "-")
        rect = self._POSITIONS.get(pos)
        if not rect:
            return {"ok": False, "error": "unknown_position", "position": position,
                    "available": sorted(self._POSITIONS)}
        W, H = self._video_wh()
        x, y, w, h = rect
        xform = {"boundsType": "OBS_BOUNDS_SCALE_INNER", "boundsAlignment": 0,
                 "boundsWidth": max(1, int(w * W)), "boundsHeight": max(1, int(h * H)),
                 "alignment": self._ALIGN_TOP_LEFT,
                 "positionX": round(x * W, 1), "positionY": round(y * H, 1)}
        if dry_run:
            return {"ok": True, "dry_run": True, "would": {
                "scene": scene_name, "source": source, "position": pos}}
        self.session.call("SetSceneItemTransform",
                           {"sceneName": scene_name, "sceneItemId": item["sceneItemId"],
                            "sceneItemTransform": xform})
        return {"ok": True, "scene": scene_name, "source": source, "position": pos}

    _FILTER_NAME = "Hermes Live Director Color"
    _FILTER_KIND = "color_filter_v2"
    _FILTER_FIELDS = {
        "brightness": ("brightness", 0.0),
        "contrast":   ("contrast",   0.0),
        "saturation": ("saturation", 0.0),
        "hue_shift":  ("hue_shift",  0.0),
        "gamma":      ("gamma",      0.0),
    }

    def apply_source_filter(self, source: str, setting: str = "brightness",
                             delta: float = 0.0, reset: bool = False,
                             dry_run: bool = False) -> dict:
        """Ensure a color_filter_v2 exists on the source and nudge one field."""
        field_name, _ = self._FILTER_FIELDS.get(setting, ("brightness", 0.0))
        filter_name = self._FILTER_NAME
        # Create if missing (idempotent)
        try:
            cur = self.session.call("GetSourceFilter",
                                     {"sourceName": source, "filterName": filter_name})
            current = cur.get("filterSettings", {}) or {}
        except OBSRequestError:
            if dry_run:
                return {"ok": True, "dry_run": True, "would": {
                    "action": "create_and_adjust", "source": source,
                    "setting": setting, "delta": delta}}
            try:
                self.session.call("CreateSourceFilter", {
                    "sourceName": source, "filterName": filter_name,
                    "filterKind": self._FILTER_KIND, "filterSettings": {},
                })
                current = {}
            except OBSRequestError as e:
                return {"ok": False, "error": "filter_unsupported",
                        "source": source, "message": e.comment or str(e.code)}
        if reset:
            new = {name: default for name, default in self._FILTER_FIELDS.values()}
        else:
            new_value = float(current.get(field_name, 0.0)) + float(delta)
            new_value = max(-1.0, min(1.0, new_value))
            new = {field_name: new_value}
        if dry_run:
            return {"ok": True, "dry_run": True, "would": {
                "source": source, "setting": setting, "new_value": new.get(field_name)}}
        self.session.call("SetSourceFilterSettings",
                           {"sourceName": source, "filterName": filter_name,
                            "filterSettings": new, "overlay": True})
        return {"ok": True, "source": source, "setting": setting,
                "value": new.get(field_name), "filter_name": filter_name}

    def set_input_volume(self, name: str, volume_db: float | None = None,
                         delta_db: float | None = None, dry_run: bool = False) -> dict:
        try:
            current = self.session.call("GetInputVolume",
                                         {"inputName": name}).get("inputVolumeDb", 0.0)
        except OBSRequestError as e:
            return {"ok": False, "error": "audio_not_found",
                    "source": name, "message": e.comment}
        if volume_db is None and delta_db is None:
            return {"ok": False, "error": "missing_argument",
                    "message": "Pass volume_db (absolute) or delta_db."}
        new = (float(volume_db) if volume_db is not None
               else float(current) + float(delta_db))
        new = max(-100.0, min(26.0, new))
        if dry_run:
            return {"ok": True, "dry_run": True, "would": {
                "source": name, "from_db": current, "to_db": new}}
        self.session.call("SetInputVolume", {"inputName": name, "inputVolumeDb": new})
        return {"ok": True, "source": name, "from_db": round(current, 1),
                "to_db": round(new, 1)}

    # -- source visibility (used by profile commands to hide sponsor, etc)
    def set_source_visible(self, scene: str, source: str, visible: bool, dry_run: bool = False) -> dict:
        try:
            items = self.session.call("GetSceneItemList", {"sceneName": scene}).get("sceneItems", [])
        except OBSRequestError as e:
            return {"ok": False, "error": "scene_not_found", "scene": scene, "message": e.comment}
        matches = [i for i in items if i["sourceName"].casefold() == source.casefold()]
        if not matches:
            return {"ok": False, "error": "source_not_in_scene", "scene": scene, "source": source,
                    "available": [i["sourceName"] for i in items]}
        item = matches[0]
        if bool(item.get("sceneItemEnabled")) == bool(visible):
            return {"ok": True, "scene": scene, "source": source, "visible": bool(visible), "changed": False}
        if dry_run:
            return {"ok": True, "dry_run": True,
                    "would": {"request": "SetSceneItemEnabled", "scene": scene,
                              "source": source, "to": bool(visible)}}
        self.session.call("SetSceneItemEnabled", {
            "sceneName": scene,
            "sceneItemId": item["sceneItemId"],
            "sceneItemEnabled": bool(visible),
        })
        return {"ok": True, "scene": scene, "source": source, "visible": bool(visible), "changed": True}
