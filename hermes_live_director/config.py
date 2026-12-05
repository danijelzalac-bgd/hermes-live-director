"""Settings, data directory and host policy."""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PLUGIN_NAME = "hermes-live-director"
PASSWORD_ENV = "OBS_WEBSOCKET_PASSWORD"
HOST_ENV = "OBS_WEBSOCKET_HOST"
PORT_ENV = "OBS_WEBSOCKET_PORT"


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 4455
    password: str | None = None
    timeout: float = 5.0
    allow_remote: bool = False
    require_human_confirm: bool = True
    dry_run_default: bool = False
    active_profile: str = "gaming"

    @property
    def is_loopback(self) -> bool:
        return is_loopback(self.host)


def is_loopback(host: str) -> bool:
    if host.lower() in ("localhost", "localhost.localdomain"):
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def check_host_allowed(s: Settings) -> None:
    if not s.is_loopback and not s.allow_remote:
        from .obs.client import OBSConnectionError
        raise OBSConnectionError(
            "remote_blocked",
            f"OBS host {s.host} is not on this machine and remote OBS is disabled.",
            "Turn on 'Allow remote OBS' in the plugin settings if OBS runs on another PC you trust.",
        )


def _as_bool(v: Any, default: bool) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "on")
    return default if v is None else bool(v)


def _cfg(ctx: Any, key: str, default: Any) -> Any:
    getter = getattr(ctx, "get_config", None) if ctx is not None else None
    if getter is None:
        return default
    try:
        value = getter(key, default=default)
    except Exception:
        return default
    return default if value in (None, "") else value


def _secret(name: str) -> str | None:
    """Secret lookup order: Hermes secret storage → env var → .env.local file."""
    try:
        from agent.secret_scope import get_secret  # type: ignore
        value = get_secret(name)
        if value:
            return value
    except Exception:
        pass
    value = os.environ.get(name)
    if value:
        return value
    # .env.local lives beside plugin.yaml and is gitignored.
    env_file = Path(__file__).resolve().parent.parent / ".env.local"
    if env_file.is_file():
        try:
            for line in env_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                key, _, val = line.partition("=")
                if key.strip() == name and val:
                    return val.strip().strip('"').strip("'")
        except OSError:
            return None
    return None


def load_settings(ctx: Any = None) -> Settings:
    host = os.environ.get(HOST_ENV) or str(_cfg(ctx, "host", "127.0.0.1"))
    port = int(os.environ.get(PORT_ENV) or _cfg(ctx, "port", 4455))
    return Settings(
        host=host.strip(),
        port=port,
        password=_secret(PASSWORD_ENV),
        timeout=float(_cfg(ctx, "timeout_seconds", 5.0)),
        allow_remote=_as_bool(_cfg(ctx, "allow_remote", False), False),
        require_human_confirm=_as_bool(_cfg(ctx, "require_human_confirm", True), True),
        dry_run_default=_as_bool(_cfg(ctx, "dry_run_default", False), False),
        active_profile=str(_cfg(ctx, "active_profile", "gaming")).lower(),
    )


def data_dir() -> Path:
    """Profile-scoped data dir that survives plugin updates."""
    override = os.environ.get("HLD_DATA_DIR")
    if override:
        path = Path(override)
    else:
        try:
            from plugins.plugin_storage import plugin_data_dir  # type: ignore
            path = Path(plugin_data_dir(PLUGIN_NAME))
        except Exception:
            home = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
            path = home / "plugin-data" / PLUGIN_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path
