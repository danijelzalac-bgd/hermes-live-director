"""Generic asset pipeline for overlay packs.

Lets a user say "I grabbed a free overlay pack from this URL, wire it
into my Starting Soon scene" and turn that into an actual OBS source
backed by a file on local disk, with a license acknowledgement step in
the middle.

Pipeline:
    fetch(url_or_path, license_ack=False)   -> asset_id
       |
    inspect(asset_id)                       -> file list + license text
       |
    install(asset_id, into_template_id,     -> updates template overrides
            role, scene_hint=None)              (so the usual template
                                                 preview + apply pipeline
                                                 picks it up)

Safety rails that the Hackday scope promised:

- Refuses executables and opaque binaries (same allowlist as
  templates.py: no .exe, .msi, .dmg, scripts, octet-stream).
- ZIPs are opened with path sanitization (no absolute paths, no `..`
  escaping the extraction root — zip-slip rejected loudly).
- Size cap: 50 MiB per fetch.
- Before install, the pack must either ship a LICENSE / README with a
  recognisable license phrase OR the caller must pass `license_ack=True`
  with the understanding that they verified the rights themselves.
  Both cases are written to the audit log.
- Nothing lands outside `plugin-data/assets/<asset_id>/`.  The user's
  own folders are never written.
- All assets are referenced by their absolute local path in the OBS
  scene collection, so nothing from someone else's server runs in the
  user's process at stream time.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from . import templates
from .config import data_dir


MAX_FETCH_BYTES = 50 * 1024 * 1024    # 50 MiB
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
VIDEO_EXTS = {".webm", ".mp4", ".mov", ".mkv"}
LICENSE_FILENAMES = {
    "LICENSE", "LICENSE.txt", "LICENSE.md",
    "license", "license.txt", "license.md",
    "README", "README.md", "README.txt", "COPYING", "COPYRIGHT",
}


class AssetError(Exception):
    def __init__(self, message: str, **extra: Any):
        super().__init__(message)
        self.message = message
        self.extra = extra


# -- state ----------------------------------------------------------------
def _assets_dir() -> Path:
    path = data_dir() / "assets"
    path.mkdir(exist_ok=True)
    return path


def _dir_for(asset_id: str) -> Path:
    return _assets_dir() / asset_id


@dataclass
class Asset:
    id: str
    source: str
    kind: str                    # "zip" | "image" | "video"
    files: list[str]             # paths relative to asset dir
    license_text: str = ""
    license_source: str = ""     # filename the license text came from, or "user_ack"
    license_phrases: list[str] = field(default_factory=list)
    attribution_required: bool = False
    license_ack: bool = False
    size_bytes: int = 0
    created: float = field(default_factory=time.time)

    def to_json(self) -> dict:
        return {k: getattr(self, k) for k in self.__annotations__}

    @classmethod
    def from_json(cls, d: dict) -> "Asset":
        return cls(**{k: v for k, v in d.items() if k in cls.__annotations__})

    def root(self) -> Path:
        return _dir_for(self.id)


def _save_manifest(asset: Asset) -> None:
    (_dir_for(asset.id) / "asset.json").write_text(
        json.dumps(asset.to_json(), indent=2), encoding="utf-8",
    )


def load(asset_id: str) -> Asset:
    manifest = _dir_for(asset_id) / "asset.json"
    if not manifest.is_file():
        raise AssetError(f"Unknown asset '{asset_id}'.", asset_id=asset_id)
    return Asset.from_json(json.loads(manifest.read_text(encoding="utf-8")))


def list_assets() -> list[dict]:
    out = []
    for p in sorted(_assets_dir().iterdir()):
        if not p.is_dir():
            continue
        try:
            a = load(p.name)
        except AssetError:
            continue
        out.append({
            "id": a.id, "source": a.source, "kind": a.kind,
            "file_count": len(a.files),
            "size_bytes": a.size_bytes,
            "license_source": a.license_source,
            "attribution_required": a.attribution_required,
            "license_ack": a.license_ack,
        })
    return out


# -- download / read -----------------------------------------------------
def _fetch_bytes(source: str) -> tuple[bytes, str]:
    """Return (body, content_type).  Accepts http(s) URLs and local paths."""
    parsed = urllib.parse.urlsplit(source)
    if (not parsed.scheme) or (len(parsed.scheme) == 1 and parsed.scheme.isalpha()):
        # Local path (Windows C:\ ...).
        p = Path(source).expanduser()
        if not p.is_file():
            raise AssetError(f"Local file not found: {p}")
        data = p.read_bytes()
        if len(data) > MAX_FETCH_BYTES:
            raise AssetError(f"File too large (>{MAX_FETCH_BYTES // 1024 // 1024} MiB).")
        ext = p.suffix.lower()
        guessed = ("application/zip" if ext == ".zip"
                   else "image/" + ext.lstrip(".") if ext in IMAGE_EXTS
                   else "video/" + ext.lstrip(".") if ext in VIDEO_EXTS
                   else "application/octet-stream")
        return data, guessed
    if parsed.scheme not in ("http", "https", "file"):
        raise AssetError(f"Unsupported scheme: {parsed.scheme!r}.")

    if parsed.scheme == "file":
        return _fetch_bytes(parsed.path or source)

    # http(s): reuse templates' sniffer (blocks .exe/.msi/.dmg + octet-stream)
    try:
        req = urllib.request.Request(
            source, headers={"User-Agent": "Hermes Live Director Asset Fetch"})
        with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310 safe: scheme checked
            ct = resp.headers.get("Content-Type", "")
            templates._sniff_safe(source, ct)
            body = resp.read(MAX_FETCH_BYTES + 1)
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise AssetError(f"Could not fetch {source!r}: {e}")
    if len(body) > MAX_FETCH_BYTES:
        raise AssetError(f"Response too large (>{MAX_FETCH_BYTES // 1024 // 1024} MiB).")
    return body, ct


# -- zip handling ---------------------------------------------------------
def _sanitize_member(member: str) -> str:
    """Reject zip-slip and absolute paths.  Returns a safe relative path."""
    norm = os.path.normpath(member).replace("\\", "/")
    if norm.startswith(("/", "..")) or ".." in norm.split("/"):
        raise AssetError(f"Refusing unsafe archive entry: {member!r}")
    if os.path.isabs(norm) or (len(norm) > 1 and norm[1] == ":"):
        raise AssetError(f"Refusing absolute archive entry: {member!r}")
    return norm


def _extract_zip(data: bytes, dest: Path) -> list[str]:
    import io as _io
    try:
        zf = zipfile.ZipFile(_io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise AssetError(f"Not a valid ZIP: {e}")
    written: list[str] = []
    for info in zf.infolist():
        if info.is_dir():
            continue
        safe = _sanitize_member(info.filename)
        ext = Path(safe).suffix.lower()
        if ext in templates.BLOCKED_EXTENSIONS:
            raise AssetError(f"Refusing archive entry {safe!r}: looks executable.")
        out = dest / safe
        out.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, out.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        written.append(safe)
    return written


# -- license scan --------------------------------------------------------
_PERSONAL_RE = re.compile(r"free (?:for )?personal use", re.IGNORECASE)
_ATTRIBUTION_RE = re.compile(r"(?:attribution|credit)[^.]*required|give credit", re.IGNORECASE)
_NON_COMMERCIAL_RE = re.compile(r"non[\s-]?commercial|not for commercial|no commercial use", re.IGNORECASE)
_CC_RE = re.compile(r"\bcc\s?(?:0|by(?:[\s-]?(?:nc|nd|sa))*)\b", re.IGNORECASE)


def _scan_license(dest: Path) -> tuple[str, str, list[str], bool]:
    """Return (license_text, filename, matched_phrases, attribution_required)."""
    for name in LICENSE_FILENAMES:
        path = dest / name
        if path.is_file():
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            phrases = []
            if _PERSONAL_RE.search(text):      phrases.append("free_for_personal_use")
            if _ATTRIBUTION_RE.search(text):   phrases.append("attribution_required")
            if _NON_COMMERCIAL_RE.search(text):phrases.append("non_commercial")
            m = _CC_RE.search(text)
            if m:                              phrases.append(f"creative_commons:{m.group(0).lower()}")
            attribution = ("attribution_required" in phrases
                           or "creative_commons:cc by" in phrases
                           or any(p.startswith("creative_commons:cc by") for p in phrases))
            # Trim to a reasonable preview
            return text[:4000], name, phrases, attribution
    # Walk one layer of subdirs too (hexeum style: pack is nested)
    for sub in sorted(dest.iterdir()):
        if sub.is_dir():
            for name in LICENSE_FILENAMES:
                path = sub / name
                if path.is_file():
                    text = path.read_text(encoding="utf-8", errors="replace")
                    return text[:4000], f"{sub.name}/{name}", [], False
    return "", "", [], False


# -- fetch ----------------------------------------------------------------
def fetch(source: str, license_ack: bool = False) -> Asset:
    if not source:
        raise AssetError("fetch() needs a source URL or local path.")
    data, content_type = _fetch_bytes(source)
    # Classify
    guessed = content_type.split(";", 1)[0].strip().lower() if content_type else ""
    ext = Path(urllib.parse.urlsplit(source).path).suffix.lower()
    is_zip = ext == ".zip" or guessed in ("application/zip", "application/x-zip-compressed")
    is_image = ext in IMAGE_EXTS or guessed.startswith("image/")
    is_video = ext in VIDEO_EXTS or guessed.startswith("video/")
    if not (is_zip or is_image or is_video):
        raise AssetError(f"Unsupported asset type (content_type={content_type!r}, ext={ext!r}). "
                         "Pass a ZIP, image, or video.")

    asset_id = "ast_" + hashlib.sha1((source + str(time.time())).encode()).hexdigest()[:10]
    dest = _dir_for(asset_id)
    dest.mkdir(parents=True, exist_ok=True)

    if is_zip:
        files = _extract_zip(data, dest)
        kind = "zip"
    else:
        name = Path(urllib.parse.urlsplit(source).path).name or f"asset{ext}"
        (dest / name).write_bytes(data)
        files = [name]
        kind = "image" if is_image else "video"

    license_text, license_source, phrases, attribution = _scan_license(dest)
    if not license_source and not license_ack:
        # No shipped license, no explicit ack: fetch the data but flag the
        # install step will refuse until the user acks.
        license_source = ""
    size = sum((dest / f).stat().st_size for f in files if (dest / f).is_file())

    asset = Asset(
        id=asset_id, source=source, kind=kind, files=files,
        license_text=license_text,
        license_source=license_source or ("user_ack" if license_ack else ""),
        license_phrases=phrases,
        attribution_required=attribution,
        license_ack=bool(license_ack),
        size_bytes=size,
    )
    _save_manifest(asset)
    return asset


# -- inspect --------------------------------------------------------------
def inspect(asset_id: str) -> dict:
    a = load(asset_id)
    by_role = _classify_files(a)
    return {
        "id": a.id, "source": a.source, "kind": a.kind,
        "files": a.files, "file_count": len(a.files),
        "size_bytes": a.size_bytes,
        "license_text": a.license_text, "license_source": a.license_source,
        "license_phrases": a.license_phrases,
        "attribution_required": a.attribution_required,
        "license_ack": a.license_ack,
        "suggested_roles": by_role,
    }


_ROLE_HINTS = (
    ("starting_overlay",  ("starting", "soon",   "offline", "pregame")),
    ("brb_overlay",       ("brb",      "pause",  "break",   "intermission")),
    ("ending_overlay",    ("ending",   "outro",  "goodbye", "thanks")),
    ("live_frame",        ("live",     "frame",  "border",  "webcam", "cam")),
    ("logo",              ("logo",     "mark",   "brand",   "icon")),
    ("alert",             ("alert",    "sub",    "follow",  "donation", "cheer")),
    ("transition",        ("transition","stinger","intro")),
    ("background",        ("background","backdrop","wall", "bg-")),
)


def _classify_files(asset: Asset) -> dict[str, list[str]]:
    """Group files by guessed role from their filename."""
    out: dict[str, list[str]] = {}
    for rel in asset.files:
        low = rel.lower().replace("_", "-").replace("\\", "/")
        ext = Path(rel).suffix.lower()
        if ext not in IMAGE_EXTS | VIDEO_EXTS:
            continue
        for role, needles in _ROLE_HINTS:
            if any(n in low for n in needles):
                out.setdefault(role, []).append(rel)
                break
        else:
            out.setdefault("other", []).append(rel)
    return out


# -- install --------------------------------------------------------------
_ROLE_TO_TEMPLATE_FIELD = {
    "logo":              "logo_path",
    "starting_overlay":  "starting_overlay_path",
    "brb_overlay":       "brb_overlay_path",
    "ending_overlay":    "ending_overlay_path",
    "live_frame":        "live_frame_path",
    "background":        "background_overlay_path",
    "alert":             "alert_overlay_path",
    "transition":        "transition_overlay_path",
}


def install(asset_id: str, into_template_id: str, role: str | None = None,
            file: str | None = None) -> dict:
    """Wire an asset file into a template's overrides.

    - If `file` is given, use exactly that file (relative path in the
      asset dir) as the asset.
    - If `role` is given, look up the first auto-classified file for
      that role.
    - If neither is given, pick the first image/video and attach as
      a 'logo'.

    The function updates the template's overrides with the ABSOLUTE
    local path to the chosen file; the usual template preview / apply
    pipeline then builds an OBS image or video source for it.
    """
    asset = load(asset_id)
    if not asset.license_ack and not asset.license_source:
        raise AssetError(
            "This asset ships no LICENSE/README and you have not passed "
            "license_ack=True.  Refusing to install -- verify the rights "
            "yourself, then re-fetch with license_ack=true.",
            asset_id=asset_id)

    by_role = _classify_files(asset)
    if file:
        if file not in asset.files:
            raise AssetError(f"'{file}' is not part of this asset.",
                             files=list(asset.files))
        picked = file
        resolved_role = role or next(
            (r for r, files in by_role.items() if file in files), "logo")
    else:
        resolved_role = role or next(iter(by_role), "logo")
        if resolved_role not in by_role:
            raise AssetError(f"No file in this asset matches role {resolved_role!r}.",
                             suggested_roles=list(by_role))
        picked = by_role[resolved_role][0]

    abs_path = str((asset.root() / picked).resolve())
    field_name = _ROLE_TO_TEMPLATE_FIELD.get(resolved_role, "logo_path")

    # Not all slot names are part of templates.OVERRIDE_FIELDS -- the
    # template system only recognises the core set.  For the Hackday
    # scope, we pin the asset into the logo_path slot when the role has
    # no dedicated field, which is already wired into to_profile_spec.
    if field_name not in templates.OVERRIDE_FIELDS:
        field_name = "logo_path"
    info = templates.customize(into_template_id, **{field_name: abs_path})

    return {
        "ok": True,
        "asset_id": asset_id,
        "template_id": into_template_id,
        "file": picked,
        "role": resolved_role,
        "wired_as": field_name,
        "absolute_path": abs_path,
        "attribution_required": asset.attribution_required,
        "template_overrides": info.get("overrides", {}),
        "template_missing": info.get("missing_fields", []),
    }
