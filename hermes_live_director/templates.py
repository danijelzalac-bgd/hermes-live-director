"""Zero-code template workflow.

Lets a user say "make my OBS look like this URL, but with my colors" and
turn that into an original, redistributable scene-collection spec the
``engine`` module can build.

Pipeline:
    import_(url_or_path)   -> template_id  (download + sniff, no execution)
       |
    analyze(template_id)   -> dict of extracted features + missing_fields
       |
    customize(template_id,
              channel_name, discord_url, logo_path, ...)
                            -> records overrides, re-checks missing_fields
       |
    preview(template_id)   -> engine.Plan   (dry-run)
       |
    apply(plan_id)         -> engine.apply_plan(...)   (writes to OBS)
       |
    restore()              -> engine restore

Safety:
- Executable downloads refused (Content-Type and extension sniffed).
- Only public HTTP/HTTPS URLs or local file paths are followed.
- Third-party images are NEVER redistributed into the OBS collection:
  the template picks up *structure* (layout, colors, text hints) and
  substitutes generic placeholders (color blocks, text labels), unless
  the user explicitly supplies their own image path for logo / sponsor.
- Nothing from the imported page reaches OBS without going through
  :func:`engine.build_plan` + :func:`engine.apply_plan`, which only know
  how to CREATE scenes in a NEW collection (never edit the user's own).

The module is pure-stdlib: ``urllib.request`` for HTTP, ``json`` for
state, ``html.parser`` and a tiny color sampler for extraction.
``Pillow`` is used *if installed* to pull dominant colors from an
image; a stub works without it so tests stay dependency-free.
"""

from __future__ import annotations

import hashlib
import html.parser
import json
import os
import re
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import data_dir
from .engine import PRESETS, _PRESET_ALIASES


TEMPLATE_TTL = 24 * 3600              # one day
MAX_FETCH_BYTES = 4 * 1024 * 1024     # 4 MB cap on fetched templates
BLOCKED_EXTENSIONS = {
    ".exe", ".msi", ".dmg", ".pkg", ".bat", ".cmd", ".ps1", ".sh", ".com",
    ".scr", ".app", ".apk", ".jar", ".vbs",
}
BLOCKED_CONTENT_TYPES = {
    "application/x-msdownload", "application/x-msdos-program",
    "application/x-dosexec", "application/x-executable",
    "application/vnd.microsoft.portable-executable",
    "application/x-apple-diskimage", "application/octet-stream",
    "application/x-shellscript",
}

# Fields a template can know about; every one has a sensible default
# so missing_fields only lists things we truly need from the user.
OVERRIDE_FIELDS = (
    "channel_name", "discord_url", "logo_path",
    "colors", "game_title",
    "webcam_position", "chat_position", "alert_position",
    "starting_text", "ending_text",
    # Overlay-pack slots, written to by live_asset_install:
    "starting_overlay_path", "brb_overlay_path", "ending_overlay_path",
    "live_frame_path", "background_overlay_path",
    "alert_overlay_path", "transition_overlay_path",
)

# Which overrides are REQUIRED before the user's template can apply
# (nothing is required unless the template itself lists it).


class TemplateError(Exception):
    def __init__(self, message: str, **extra: Any):
        super().__init__(message)
        self.message = message
        self.extra = extra


# -- state ----------------------------------------------------------------
def _templates_dir() -> Path:
    path = data_dir() / "templates"
    path.mkdir(exist_ok=True)
    return path


@dataclass
class Template:
    id: str
    source: str                       # original URL or file path
    source_kind: str                  # "url" | "image" | "preset"
    title: str
    palette: list[str]                # hex colors, dominant first
    required_fields: list[str] = field(default_factory=list)
    recommended_fields: list[str] = field(default_factory=list)
    overrides: dict[str, Any] = field(default_factory=dict)
    license_notice: str = ""
    scenes: list[str] = field(default_factory=list)
    hints: dict[str, Any] = field(default_factory=dict)   # raw extracted hints
    created: float = field(default_factory=time.time)

    def missing_fields(self) -> list[str]:
        return [f for f in self.required_fields if not self.overrides.get(f)]

    def to_json(self) -> dict:
        return {
            "id": self.id, "source": self.source, "source_kind": self.source_kind,
            "title": self.title, "palette": self.palette,
            "required_fields": self.required_fields,
            "recommended_fields": self.recommended_fields,
            "overrides": self.overrides,
            "license_notice": self.license_notice,
            "scenes": self.scenes, "hints": self.hints,
            "created": self.created,
        }

    @classmethod
    def from_json(cls, d: dict) -> "Template":
        return cls(**{k: v for k, v in d.items() if k in cls.__annotations__})


def save(tpl: Template) -> None:
    (_templates_dir() / f"{tpl.id}.json").write_text(
        json.dumps(tpl.to_json(), indent=2), encoding="utf-8",
    )


def load(template_id: str) -> Template:
    path = _templates_dir() / f"{template_id}.json"
    if not path.is_file():
        raise TemplateError(f"Unknown template '{template_id}'.", template_id=template_id)
    data = json.loads(path.read_text(encoding="utf-8"))
    return Template.from_json(data)


def list_templates() -> list[dict]:
    out = []
    for p in sorted(_templates_dir().glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            out.append({
                "id": d.get("id"), "title": d.get("title"),
                "source_kind": d.get("source_kind"),
                "missing": [f for f in d.get("required_fields", [])
                            if not d.get("overrides", {}).get(f)],
                "created": d.get("created"),
            })
        except (OSError, ValueError):
            continue
    return out


# -- fetch + sniff --------------------------------------------------------
def _sniff_safe(url: str, content_type: str | None) -> None:
    """Refuse URLs that would download an executable."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https", "file"):
        raise TemplateError(f"Unsupported scheme: {parsed.scheme!r}.")
    ext = Path(parsed.path).suffix.lower()
    if ext in BLOCKED_EXTENSIONS:
        raise TemplateError(f"Refusing to fetch {ext!r}: looks like an executable.")
    if content_type:
        base = content_type.split(";", 1)[0].strip().lower()
        if base in BLOCKED_CONTENT_TYPES:
            raise TemplateError(
                f"Refusing content-type {base!r}: likely an executable or opaque binary."
            )


def _fetch_url(url: str) -> tuple[bytes, str]:
    """Return (body, content_type). Capped at MAX_FETCH_BYTES."""
    req = urllib.request.Request(url, headers={"User-Agent": "Hermes Live Director Template Import"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 safe: scheme pre-checked
            ct = resp.headers.get("Content-Type", "")
            _sniff_safe(url, ct)
            body = resp.read(MAX_FETCH_BYTES + 1)
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise TemplateError(f"Could not fetch {url!r}: {e}")
    if len(body) > MAX_FETCH_BYTES:
        raise TemplateError(f"Response too large (>{MAX_FETCH_BYTES // 1024 // 1024} MiB).")
    return body, ct


def _is_image_path(path_or_url: str) -> bool:
    return Path(urllib.parse.urlsplit(path_or_url).path).suffix.lower() in (
        ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp",
    )


# -- color extraction -----------------------------------------------------
def _hex(rgb: tuple[int, int, int]) -> str:
    r, g, b = (max(0, min(255, int(c))) for c in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def _palette_from_image(data: bytes, max_colors: int = 6) -> list[str]:
    """Dominant colors from an image, using Pillow when available."""
    try:
        from PIL import Image  # type: ignore
        import io as _io
        img = Image.open(_io.BytesIO(data)).convert("RGB").resize((96, 96))
        # Quantize to ~16 colors then order by cluster size
        pal = img.quantize(colors=16).convert("RGB")
        from collections import Counter
        colors = Counter(pal.getdata())
        return [_hex(rgb) for rgb, _ in colors.most_common(max_colors)]
    except Exception:
        # No Pillow or image couldn't be parsed: return a generic palette.
        return ["#0F172A", "#1E293B", "#334155", "#CBD5E1", "#F97316", "#8B5CF6"][:max_colors]


# -- HTML extraction ------------------------------------------------------
_COLOR_RE = re.compile(r"#(?:[0-9A-Fa-f]{3}){1,2}\b")


class _TitleExtractor(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: str = ""
        self.og: dict[str, str] = {}
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        d = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            prop = (d.get("property") or d.get("name") or "").lower()
            if prop in ("og:title", "twitter:title"):
                self.og["title"] = d.get("content") or ""
            if prop == "og:image":
                self.og["image"] = d.get("content") or ""
            if prop == "og:description":
                self.og["description"] = d.get("content") or ""
            if prop == "theme-color":
                self.og["theme_color"] = d.get("content") or ""

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title and not self.title:
            self.title = data.strip()[:120]


def _extract_html(body_bytes: bytes, base_url: str) -> dict[str, Any]:
    try:
        text = body_bytes.decode("utf-8", "replace")
    except Exception:
        return {"title": "", "og": {}, "colors": [], "scene_hints": []}
    tx = _TitleExtractor()
    try:
        tx.feed(text)
    except Exception:
        pass
    colors = list(dict.fromkeys(_COLOR_RE.findall(text)))[:12]
    # Scene-name hints: look for common streaming words so we can seed scene_order
    lowered = text.lower()
    hints = []
    for name, probe in (
        ("Starting Soon", ("starting soon", "be right back", "brb")),
        ("Live",          ("live", "on air", "uživo", "uzivo")),
        ("BRB",           ("brb", "be right back")),
        ("Ending",        ("ending", "outro", "thanks for watching", "kraj")),
        ("Replay",        ("replay", "instant replay")),
    ):
        if any(p in lowered for p in probe):
            hints.append(name)
    title = tx.og.get("title") or tx.title or urllib.parse.urlsplit(base_url).netloc
    return {"title": title[:120], "og": tx.og, "colors": colors, "scene_hints": hints}


# -- preset fallback ------------------------------------------------------
_BUNDLED_PRESETS: dict[str, dict] = {
    "preset/gaming-minimalist": {
        "title": "Minimalist Gaming",
        "palette": ["#0F172A", "#1E293B", "#8B5CF6", "#F97316", "#F8FAFC"],
        "scenes": ["Starting Soon", "Live", "BRB", "Ending"],
        "required_fields": ["channel_name"],
        "recommended_fields": ["logo_path", "discord_url", "webcam_position"],
    },
    "preset/podcast-cozy": {
        "title": "Cozy Podcast",
        "palette": ["#111827", "#10B981", "#CBD5E1", "#F8FAFC"],
        "scenes": ["Starting Soon", "Host Only", "Host and Guest", "Break", "Outro"],
        "required_fields": ["channel_name"],
        "recommended_fields": ["logo_path", "discord_url"],
    },
    "preset/sport-broadcast": {
        "title": "Sport Broadcast",
        "palette": ["#0B0B0F", "#E61010", "#FFFFFF", "#D4D4D8"],
        "scenes": ["Pre-Match", "Live", "Break", "Replay", "Full Time"],
        "required_fields": ["channel_name"],
        "recommended_fields": ["logo_path", "colors"],
    },
}


def _preset_template(preset_id: str) -> Template:
    key = preset_id if preset_id.startswith("preset/") else f"preset/{preset_id}"
    if key not in _BUNDLED_PRESETS:
        raise TemplateError(
            f"Unknown preset '{preset_id}'. Available: " + ", ".join(sorted(_BUNDLED_PRESETS))
        )
    meta = _BUNDLED_PRESETS[key]
    tid = "tpl_" + hashlib.sha1(key.encode()).hexdigest()[:10]
    return Template(
        id=tid, source=key, source_kind="preset",
        title=meta["title"], palette=list(meta["palette"]),
        required_fields=list(meta["required_fields"]),
        recommended_fields=list(meta["recommended_fields"]),
        scenes=list(meta["scenes"]),
        license_notice="Bundled preset. All generated assets are original.",
    )


# -- public API -----------------------------------------------------------
def import_template(source: str) -> Template:
    """Fetch the reference and produce a new Template id."""
    if not source:
        raise TemplateError("Pass a URL, a local image path, or a preset id.")
    source = source.strip()

    # Preset shortcut
    if source.startswith("preset/") or source in _BUNDLED_PRESETS:
        tpl = _preset_template(source)
        save(tpl)
        return tpl

    # On Windows a bare local path 'C:\...' parses with scheme 'c'; detect
    # it by length (single-char scheme is a Windows drive letter, never a
    # real URL scheme) and treat as a local file.
    parsed = urllib.parse.urlsplit(source)
    if (not parsed.scheme) or (len(parsed.scheme) == 1 and parsed.scheme.isalpha()):
        return _import_local(source)
    if parsed.scheme in ("http", "https"):
        return _import_url(source)
    if parsed.scheme == "file":
        return _import_local(parsed.path or source)
    raise TemplateError(f"Unsupported source scheme: {parsed.scheme!r}.")


def _import_local(path: str) -> Template:
    p = Path(path).expanduser()
    if not p.is_file():
        raise TemplateError(f"Local file not found: {p}")
    ext = p.suffix.lower()
    if ext in BLOCKED_EXTENSIONS:
        raise TemplateError(f"Refusing {ext!r}: looks like an executable.")
    data = p.read_bytes()
    if len(data) > MAX_FETCH_BYTES:
        raise TemplateError(f"File too large (>{MAX_FETCH_BYTES // 1024 // 1024} MiB).")
    if _is_image_path(str(p)):
        palette = _palette_from_image(data)
        title = p.stem.replace("-", " ").replace("_", " ").title()[:120]
        scenes = ["Starting Soon", "Live", "BRB", "Ending"]
        hints = {"from_image": True}
        source_kind = "image"
        license_notice = "Local file, assumed yours. Only its colors are reused; no bytes are embedded."
    else:
        text = data.decode("utf-8", "replace")
        extracted = _extract_html(data, p.as_uri())
        title = extracted["title"]
        palette = extracted["colors"] or ["#0F172A", "#8B5CF6", "#F8FAFC"]
        scenes = extracted["scene_hints"] or ["Starting Soon", "Live", "BRB", "Ending"]
        hints = {"og": extracted["og"]}
        source_kind = "url"
        license_notice = ("Imported from a local HTML file. Only the extracted structure is reused "
                          "(colors, scene names, titles); third-party assets are NOT embedded.")
    tid = "tpl_" + hashlib.sha1((str(p) + str(time.time())).encode()).hexdigest()[:10]
    tpl = Template(
        id=tid, source=str(p), source_kind=source_kind,
        title=title or p.stem, palette=palette[:6],
        required_fields=["channel_name"],
        recommended_fields=["logo_path", "discord_url", "webcam_position"],
        scenes=scenes, hints=hints, license_notice=license_notice,
    )
    save(tpl)
    return tpl


def _import_url(url: str) -> Template:
    _sniff_safe(url, None)
    body, content_type = _fetch_url(url)
    base = content_type.split(";", 1)[0].strip().lower() if content_type else ""
    is_image = base.startswith("image/") or _is_image_path(url)
    source_kind = "image" if is_image else "url"

    if is_image:
        palette = _palette_from_image(body)
        title = Path(urllib.parse.urlsplit(url).path).stem.replace("-", " ").title()[:120] or url
        scenes = ["Starting Soon", "Live", "BRB", "Ending"]
        hints = {"url": url, "content_type": content_type}
        license_notice = (
            "Imported from a public image URL. Only the derived palette is reused; "
            "the image itself is NOT re-hosted or embedded in your OBS scene collection."
        )
    else:
        extracted = _extract_html(body, url)
        title = extracted["title"] or urllib.parse.urlsplit(url).netloc
        palette = extracted["colors"] or ["#0F172A", "#8B5CF6", "#F8FAFC"]
        scenes = extracted["scene_hints"] or ["Starting Soon", "Live", "BRB", "Ending"]
        hints = {"og": extracted["og"], "url": url, "content_type": content_type}
        license_notice = (
            "Imported from a public URL. Only structural hints (title, colors, suggested "
            "scene names) are reused; third-party assets are NOT embedded in your scene "
            "collection unless you supply your own `logo_path`."
        )

    tid = "tpl_" + hashlib.sha1((url + str(time.time())).encode()).hexdigest()[:10]
    tpl = Template(
        id=tid, source=url, source_kind=source_kind,
        title=title[:120], palette=palette[:6],
        required_fields=["channel_name"],
        recommended_fields=["logo_path", "discord_url", "webcam_position"],
        scenes=scenes, hints=hints, license_notice=license_notice,
    )
    save(tpl)
    return tpl


def analyze(template_id: str) -> dict:
    tpl = load(template_id)
    return {
        "id": tpl.id, "title": tpl.title,
        "source": tpl.source, "source_kind": tpl.source_kind,
        "palette": tpl.palette, "scenes": tpl.scenes,
        "required_fields": tpl.required_fields,
        "recommended_fields": tpl.recommended_fields,
        "overrides": tpl.overrides,
        "missing_fields": tpl.missing_fields(),
        "license_notice": tpl.license_notice,
    }


def customize(template_id: str, **overrides: Any) -> dict:
    tpl = load(template_id)
    # Drop None / empty-string overrides so an explicit null clears, non-explicit skips.
    cleaned = {}
    for k, v in overrides.items():
        if k not in OVERRIDE_FIELDS:
            raise TemplateError(f"Unknown override field: {k!r}.",
                                allowed=list(OVERRIDE_FIELDS))
        if isinstance(v, str):
            v = v.strip()
            if not v:
                continue
        cleaned[k] = v
    # Position aliases → canonical preset names.
    for pos_field in ("webcam_position", "chat_position", "alert_position"):
        val = cleaned.get(pos_field)
        if isinstance(val, str):
            key = _PRESET_ALIASES.get(val.lower(), val.lower().replace(" ", "-"))
            if key not in PRESETS:
                raise TemplateError(f"Unknown position {val!r} for {pos_field}.",
                                    positions=sorted(PRESETS))
            cleaned[pos_field] = key
    tpl.overrides.update(cleaned)
    save(tpl)
    return analyze(template_id)


def to_profile_spec(template_id: str) -> dict:
    """Project a Template into the shape engine.build_plan expects."""
    tpl = load(template_id)
    missing = tpl.missing_fields()
    if missing:
        raise TemplateError(
            f"Missing required fields: {', '.join(missing)}. "
            f"Call live_template_customize with those first.",
            missing_fields=missing,
        )
    palette = tpl.palette or ["#0F172A", "#8B5CF6", "#F8FAFC"]
    accent = (tpl.overrides.get("colors") or {}).get("accent") if isinstance(
        tpl.overrides.get("colors"), dict) else None
    background = (tpl.overrides.get("colors") or {}).get("background") if isinstance(
        tpl.overrides.get("colors"), dict) else None
    background = background or palette[0]
    accent = accent or (palette[2] if len(palette) >= 3 else palette[-1])

    channel = tpl.overrides.get("channel_name", "Channel")
    discord = tpl.overrides.get("discord_url", "")
    logo = tpl.overrides.get("logo_path", "")
    game_title = tpl.overrides.get("game_title", channel)
    webcam_at = tpl.overrides.get("webcam_position") or "top-right"
    chat_at = tpl.overrides.get("chat_position") or "right-panel"
    alert_at = tpl.overrides.get("alert_position") or "top-left"
    starting = tpl.overrides.get("starting_text", "Starting soon")
    ending = tpl.overrides.get("ending_text", "Thanks for watching")

    sources = {
        "Background":   {"role": "color", "color": background},
        "Accent Line":  {"role": "color", "color": accent},
        "Headline":     {"role": "text",  "text": starting, "size": 128},
        "Channel Name": {"role": "text",  "text": channel,  "size": 64, "color": palette[-1]},
        "Game Title":   {"role": "text",  "text": game_title, "size": 72},
        "Ending Text":  {"role": "text",  "text": ending, "size": 112},
        "Game":         {"role": "game"},
        "Webcam":       {"role": "camera"},
    }
    if logo:
        sources["Logo"] = {"role": "image", "file": logo, "requires": "logo_path"}
    if discord:
        sources["Discord URL"] = {"role": "text", "text": discord, "size": 36,
                                   "color": palette[-1]}

    scenes: dict[str, list[dict]] = {}
    for name in tpl.scenes or ["Starting Soon", "Live", "BRB", "Ending"]:
        low = name.lower()
        if "starting" in low or "soon" in low:
            scene_items = [
                {"source": "Background"},
                {"source": "Headline", "at": [0.1, 0.32, 0.8, 0.2]},
                {"source": "Accent Line", "at": [0.35, 0.55, 0.3, 0.008]},
                {"source": "Channel Name", "at": [0.15, 0.6, 0.7, 0.1]},
            ]
            if logo:
                scene_items.append({"source": "Logo", "at": [0.42, 0.14, 0.16, 0.16]})
            if discord:
                scene_items.append({"source": "Discord URL", "at": [0.1, 0.9, 0.8, 0.06]})
        elif "live" in low or "gameplay" in low or "host" in low or "guest" in low:
            scene_items = [
                {"source": "Game"},
                {"source": "Webcam", "at": webcam_at, "movable": True},
            ]
            if logo:
                scene_items.append({"source": "Logo", "at": alert_at})
            if discord:
                scene_items.append({"source": "Discord URL", "at": [0.02, 0.94, 0.4, 0.045]})
        elif "brb" in low or "break" in low or "pause" in low:
            scene_items = [
                {"source": "Background"},
                {"source": "Headline", "at": [0.1, 0.38, 0.8, 0.2]},
                {"source": "Accent Line", "at": [0.35, 0.61, 0.3, 0.008]},
            ]
        elif "ending" in low or "outro" in low or "kraj" in low or "full time" in low:
            scene_items = [
                {"source": "Background"},
                {"source": "Ending Text", "at": [0.1, 0.36, 0.8, 0.2]},
                {"source": "Channel Name", "at": [0.15, 0.6, 0.7, 0.1]},
            ]
            if discord:
                scene_items.append({"source": "Discord URL", "at": [0.1, 0.78, 0.8, 0.06]})
        else:
            scene_items = [
                {"source": "Background"},
                {"source": "Channel Name", "at": [0.1, 0.45, 0.8, 0.1]},
            ]
        scenes[name] = scene_items

    return {
        "id": f"tpl-{tpl.id}",
        "name": f"Template: {tpl.title}",
        "collection": f"Hermes Live Director - {channel} Template",
        "description": tpl.license_notice,
        "start_scene": next(iter(scenes), "Starting Soon"),
        "transition": {"name": "Fade", "duration_ms": 300},
        "variables": {},
        "sources": sources,
        "scenes": scenes,
    }
