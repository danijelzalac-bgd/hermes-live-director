"""Profile-building engine: turn a JSON profile spec into a complete OBS
scene collection in one planned, confirmed step.

Lifted from Hermes Stream Director 0.2 (profile_engine.py) and adapted to
Live Director's imports.  The original safety model is kept intact:

    - the engine NEVER edits the user's existing scene collection;
    - it builds a NEW collection ('Hermes Live Director — Gaming', etc.);
    - the user's previous collection is remembered so 'restore' switches
      straight back;
    - every mutation starts with a plan (dry-run) that returns a plan_id;
      apply refuses to run without one;
    - if apply fails half-way, it switches back to the previous collection
      automatically.

Flow:  plan(profile_id, variables, positions) -> plan_id
       apply(plan_id)                           -> built collection
       restore()                                -> previous collection
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .obs.client import OBSConnectionError, OBSRequestError

SPEC_DIR = Path(__file__).parent / "specs"
PLAN_TTL = 900  # seconds a plan stays valid after plan()

# Camera input kinds OBS exposes per platform.  For each, the OBS property
# name that lists the connected devices.
CAMERA_KINDS = {
    "dshow_input": "video_device_id",
    "v4l2_input": "device_id",
    "av_capture_input": "device",
    "av_capture_input_v2": "device",
    "macos-avcapture": "device",
}

# Preferred input kinds per role, first available wins (Windows, macOS, Linux).
ROLE_KINDS = {
    "text":    ["text_gdiplus_v3", "text_gdiplus_v2", "text_gdiplus",
                "text_ft2_source_v2", "text_ft2_source"],
    "color":   ["color_source_v3", "color_source_v2", "color_source"],
    "camera":  ["dshow_input", "av_capture_input_v2", "macos-avcapture",
                "av_capture_input", "v4l2_input"],
    "game":    ["game_capture", "screen_capture", "monitor_capture",
                "xshm_input_v2", "xshm_input", "pipewire-screen-capture-source"],
    "display": ["monitor_capture", "screen_capture", "xshm_input_v2", "xshm_input",
                "pipewire-screen-capture-source", "display_capture"],
    "browser": ["browser_source"],
    "image":   ["image_source"],
}

# Rects are fractions of the canvas: (x, y, width, height).
PRESETS = {
    "fill":         (0.0,  0.0,  1.0,  1.0),
    "top-left":     (0.02, 0.03, 0.25, 0.25),
    "top-right":    (0.73, 0.03, 0.25, 0.25),
    "bottom-left":  (0.02, 0.72, 0.25, 0.25),
    "bottom-right": (0.73, 0.72, 0.25, 0.25),
    "center":       (0.2,  0.2,  0.6,  0.6),
    "left-panel":   (0.0,  0.0,  0.7,  1.0),
    "right-panel":  (0.7,  0.0,  0.3,  1.0),
}

# Aliases for how the user's own words might reach us.
_PRESET_ALIASES = {
    "gore desno": "top-right", "gore levo": "top-left",
    "dole desno": "bottom-right", "dole levo": "bottom-left",
    "centar": "center", "sredina": "center", "ceo ekran": "fill",
    "upper right": "top-right", "upper left": "top-left",
    "lower right": "bottom-right", "lower left": "bottom-left",
    "full": "fill", "fullscreen": "fill",
}

ALIGN_TOP_LEFT = 5  # OBS_ALIGN_TOP | OBS_ALIGN_LEFT


class ProfileError(Exception):
    def __init__(self, message: str, **extra: Any):
        super().__init__(message)
        self.message = message
        self.extra = extra


# -- loading -------------------------------------------------------------
def _yaml_loader():
    """YAML is optional: JSON profiles always work; YAML needs PyYAML."""
    try:
        import yaml  # type: ignore
        return yaml.safe_load
    except ImportError:
        return None


def _read_spec(path: Path) -> dict:
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix == ".json":
        try:
            return json.loads(text)
        except ValueError as e:
            raise ProfileError(f"{path.name}: invalid JSON ({e})")
    loader = _yaml_loader()
    if loader is None:
        raise ProfileError(f"{path.name}: YAML profile specs need PyYAML; save as .json instead.")
    return loader(text)


def load_specs(directory: Path | None = None) -> dict[str, dict]:
    """Load every bundled profile spec (JSON) in the specs/ dir."""
    directory = directory or SPEC_DIR
    out: dict[str, dict] = {}
    if not directory.is_dir():
        return out
    for path in sorted(directory.glob("*.json")):
        data = _read_spec(path)
        validate_spec(data, path.name)
        out[data["id"]] = data
    return out


def validate_spec(p: Any, origin: str = "spec") -> None:
    if not isinstance(p, dict):
        raise ProfileError(f"{origin}: a profile must be an object")
    for key in ("id", "name", "collection", "sources", "scenes"):
        if key not in p:
            raise ProfileError(f"{origin}: missing '{key}'")
    for name, spec in p["sources"].items():
        if spec.get("role") not in ROLE_KINDS:
            raise ProfileError(f"{origin}: source '{name}' has unknown role {spec.get('role')!r}")
    for scene, items in p["scenes"].items():
        for item in items:
            if item.get("source") not in p["sources"]:
                raise ProfileError(f"{origin}: scene '{scene}' uses unknown source {item.get('source')!r}")
            resolve_rect(item.get("at", "fill"))
    if p.get("start_scene") and p["start_scene"] not in p["scenes"]:
        raise ProfileError(f"{origin}: start_scene is not a scene")


# -- helpers -------------------------------------------------------------
class _SafeVars(dict):
    def __missing__(self, key):
        return ""


def fmt(template: Any, variables: dict) -> str:
    return str(template).format_map(_SafeVars(variables)) if template is not None else ""


def abgr(color: str) -> int:
    """'#RRGGBB' or '#AARRGGBB' → OBS's 0xAABBGGRR integer."""
    c = color.strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}|[0-9a-fA-F]{8}", c):
        raise ProfileError(f"Bad color {color!r}; use #RRGGBB or #AARRGGBB.")
    a, rgb = (int(c[:2], 16), c[2:]) if len(c) == 8 else (255, c)
    r, g, b = int(rgb[0:2], 16), int(rgb[2:4], 16), int(rgb[4:6], 16)
    return (a << 24) | (b << 16) | (g << 8) | r


def resolve_rect(at: Any) -> tuple[float, float, float, float]:
    if isinstance(at, str):
        key = _PRESET_ALIASES.get(at.strip().lower(), at.strip().lower().replace(" ", "-"))
        if key not in PRESETS:
            raise ProfileError(f"Unknown position {at!r}.", positions=sorted(PRESETS))
        return PRESETS[key]
    if isinstance(at, (list, tuple)) and len(at) == 4 and all(isinstance(v, (int, float)) for v in at):
        x, y, w, h = (float(v) for v in at)
        if not (0 <= x <= 1 and 0 <= y <= 1 and 0 < w <= 1 and 0 < h <= 1):
            raise ProfileError(f"Rect {at!r} must be fractions of the canvas between 0 and 1.")
        return (x, y, w, h)
    raise ProfileError(f"Bad position {at!r}.", positions=sorted(PRESETS))


def pick_kind(role: str, available: set[str]) -> str | None:
    return next((k for k in ROLE_KINDS[role] if k in available), None)


def _unversioned(kind: str) -> str:
    return re.sub(r"_v\d+$", "", kind)


def input_settings(spec: dict, kind: str, variables: dict, canvas: tuple[int, int]) -> dict:
    role = spec["role"]
    if role == "text":
        size = int(spec.get("size", 96))
        color = abgr(fmt(spec.get("color", "#FFFFFF"), variables))
        text = fmt(spec.get("text", ""), variables)
        if kind.startswith("text_gdiplus"):
            return {"text": text,
                    "font": {"face": spec.get("font", "Arial"), "size": size,
                             "style": "Bold", "flags": 1},
                    "color": color, "align": "center", "valign": "center"}
        return {"text": text,
                "font": {"face": spec.get("font", "Sans Serif"), "size": size,
                         "style": "Bold", "flags": 1},
                "color1": color, "color2": color}
    if role == "color":
        return {"color": abgr(fmt(spec.get("color", "#000000"), variables)),
                "width": canvas[0], "height": canvas[1]}
    if role == "browser":
        return {"url": fmt(spec.get("url", ""), variables),
                "width": int(spec.get("width", 400)),
                "height": int(spec.get("height", 800))}
    if role == "image":
        return {"file": fmt(spec.get("file", ""), variables)}
    if role == "game" and kind == "game_capture":
        return {"capture_mode": "any_fullscreen"}
    return {}


# -- planning ------------------------------------------------------------
@dataclass
class Plan:
    plan_id: str
    profile: str
    collection: str
    previous_collection: str
    canvas: tuple[int, int]
    start_scene: str
    sources: dict[str, dict]
    scenes: list[dict]
    skipped: list[dict] = field(default_factory=list)
    transition: dict | None = None
    created: float = field(default_factory=time.monotonic)

    def summary(self) -> str:
        lines = [f"Create a NEW scene collection '{self.collection}'. Your current collection "
                 f"'{self.previous_collection}' is not modified; 'restore' switches back to it.",
                 f"{len(self.scenes)} scenes:"]
        for sc in self.scenes:
            lines.append(f"  - {sc['name']}: " + ", ".join(i["source"] for i in sc["items"]))
        lines.append(f"{len(self.sources)} sources:")
        for name, s in self.sources.items():
            note = " (picks your first camera)" if s["role"] == "camera" else ""
            lines.append(f"  - {name} -> {s['kind']}{note}")
        for sk in self.skipped:
            lines.append(f"  (skipped) {sk['source']}: {sk['reason']}")
        lines.append(f"Starts on scene '{self.start_scene}'.")
        return "\n".join(lines)

    def public(self) -> dict:
        d = asdict(self)
        d.pop("created")
        return d


def build_plan(profile: dict, variables: dict | None, positions: dict | None,
               available_kinds: set[str], canvas: tuple[int, int],
               existing_collections: list[str], current_collection: str) -> Plan:
    variables = {**{k: str(v) for k, v in (profile.get("variables") or {}).items()},
                 **{k: str(v) for k, v in (variables or {}).items()}}
    positions = dict(positions or {})
    movable = {i["source"] for items in profile["scenes"].values()
               for i in items if i.get("movable")}
    for src in positions:
        if src not in movable:
            raise ProfileError(f"'{src}' cannot be repositioned in this profile.",
                               movable=sorted(movable))
        resolve_rect(positions[src])

    sources: dict[str, dict] = {}
    skipped: list[dict] = []
    for name, spec in profile["sources"].items():
        req = spec.get("requires")
        if req and not variables.get(req):
            skipped.append({"source": name, "reason": f"no '{req}' given"})
            continue
        kind = pick_kind(spec["role"], available_kinds)
        if not kind:
            skipped.append({"source": name,
                            "reason": f"this OBS has no {spec['role']} source type"})
            continue
        sources[name] = {"role": spec["role"], "kind": kind,
                         "settings": input_settings(spec, kind, variables, canvas)}

    scenes = []
    for scene_name, items in profile["scenes"].items():
        placed = []
        for item in items:
            src = item["source"]
            if src not in sources:
                continue
            at = positions[src] if item.get("movable") and src in positions else item.get("at", "fill")
            placed.append({"source": src, "rect": list(resolve_rect(at)),
                           "visible": bool(item.get("visible", True))})
        scenes.append({"name": fmt(scene_name, variables), "items": placed})

    base = fmt(profile["collection"], variables)
    collection, n = base, 2
    while collection in existing_collections:
        collection, n = f"{base} {n}", n + 1

    digest = hashlib.sha1(
        json.dumps([profile["id"], variables, positions, collection, sorted(sources)],
                   sort_keys=True).encode()
    ).hexdigest()[:8]
    start = fmt(profile.get("start_scene") or next(iter(profile["scenes"])), variables)
    return Plan(plan_id=digest, profile=profile["id"], collection=collection,
                previous_collection=current_collection, canvas=canvas, start_scene=start,
                sources=sources, scenes=scenes, skipped=skipped,
                transition=profile.get("transition"))


# -- applying ------------------------------------------------------------
def _transform(rect: list[float], canvas: tuple[int, int], role: str) -> dict:
    x, y, w, h = rect
    W, H = canvas
    return {"positionX": round(x * W, 2), "positionY": round(y * H, 2),
            "alignment": ALIGN_TOP_LEFT,
            "boundsType": "OBS_BOUNDS_STRETCH" if role == "color" else "OBS_BOUNDS_SCALE_INNER",
            "boundsAlignment": 0,
            "boundsWidth":  max(1.0, round(w * W, 2)),
            "boundsHeight": max(1.0, round(h * H, 2))}


def _pick_camera(call, name: str, kind: str) -> str | None:
    prop = CAMERA_KINDS.get(_unversioned(kind)) or CAMERA_KINDS.get(kind)
    if not prop:
        return None
    try:
        items = call("GetInputPropertiesListPropertyItems",
                     {"inputName": name, "propertyName": prop}).get("propertyItems", [])
    except OBSRequestError:
        return None
    first = next((i for i in items if i.get("itemEnabled", True) and i.get("itemValue")), None)
    if not first:
        return None
    call("SetInputSettings",
         {"inputName": name, "inputSettings": {prop: first["itemValue"]}, "overlay": True})
    return first.get("itemName") or first["itemValue"]


def apply_plan(call, plan: Plan) -> dict:
    """Build the collection. On failure, switch back to the previous collection."""
    call("CreateSceneCollection", {"sceneCollectionName": plan.collection}, timeout=30)
    notes: list[str] = []
    try:
        default_scenes = [s["sceneName"] for s in call("GetSceneList").get("scenes", [])]
        created: set[str] = set()
        for scene in plan.scenes:
            if scene["name"] not in default_scenes:
                call("CreateScene", {"sceneName": scene["name"]})
            for item in scene["items"]:
                name = item["source"]
                src = plan.sources[name]
                if name not in created:
                    res = call("CreateInput",
                               {"sceneName": scene["name"], "inputName": name,
                                "inputKind": src["kind"], "inputSettings": src["settings"],
                                "sceneItemEnabled": item["visible"]})
                    created.add(name)
                    if src["role"] == "camera":
                        cam = _pick_camera(call, name, src["kind"])
                        notes.append(f"Camera: {cam}" if cam else
                                     "No camera found: pick one in the Webcam source properties.")
                else:
                    res = call("CreateSceneItem",
                               {"sceneName": scene["name"], "sourceName": name,
                                "sceneItemEnabled": item["visible"]})
                call("SetSceneItemTransform",
                     {"sceneName": scene["name"], "sceneItemId": res["sceneItemId"],
                      "sceneItemTransform": _transform(item["rect"], plan.canvas, src["role"])})
        if plan.transition:
            try:
                call("SetCurrentSceneTransition",
                     {"transitionName": plan.transition.get("name", "Fade")})
                if plan.transition.get("duration_ms"):
                    call("SetCurrentSceneTransitionDuration",
                         {"transitionDuration": int(plan.transition["duration_ms"])})
            except OBSRequestError:
                notes.append("Could not set the transition (kept OBS default).")
        call("SetCurrentProgramScene", {"sceneName": plan.start_scene})
        planned = {s["name"] for s in plan.scenes}
        for leftover in default_scenes:
            if leftover not in planned and not call("GetSceneItemList",
                                                     {"sceneName": leftover}).get("sceneItems"):
                try:
                    call("RemoveScene", {"sceneName": leftover})
                except OBSRequestError:
                    pass
    except (OBSRequestError, OBSConnectionError) as e:
        try:
            call("SetCurrentSceneCollection",
                 {"sceneCollectionName": plan.previous_collection}, timeout=30)
            back = f"Switched back to '{plan.previous_collection}'."
        except (OBSRequestError, OBSConnectionError):
            back = (f"Could not switch back automatically; "
                    f"pick '{plan.previous_collection}' in Scene Collection menu.")
        raise ProfileError(f"Building '{plan.collection}' failed: {e}. {back}",
                           partial_collection=plan.collection)
    return {"collection": plan.collection, "previous_collection": plan.previous_collection,
            "live_scene": plan.start_scene,
            "scenes": [s["name"] for s in plan.scenes], "notes": notes}
