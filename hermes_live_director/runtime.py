"""Shared runtime: settings, OBS session + adapter, audit log, confirm box."""

from __future__ import annotations

import time
from typing import Any, Callable

from .audit import AuditLog
from .config import Settings, data_dir, load_settings
from .obs.adapter import OBSAdapter
from .obs.client import OBSConnectionError, OBSRequestError, OBSSession
from .safety import ConfirmBox


class Runtime:
    """Everything the tools and commands share for one plugin instance."""

    def __init__(
        self, ctx: Any = None,
        settings_loader: Callable[[], Settings] | None = None,
        session: Any | None = None,
    ):
        self.ctx = ctx
        self._load = settings_loader or (lambda: load_settings(ctx))
        self.session = session if session is not None else OBSSession(self.settings)
        self.adapter = OBSAdapter(self.session)
        self.audit = AuditLog(data_dir)
        self.confirm = ConfirmBox()
        # Plan cache for live_build: plan_id -> Plan, cleaned on each call.
        self.plans: dict[str, Any] = {}

    def settings(self) -> Settings:
        return self._load()

    # -- stream go-live / stop plumbing ---------------------------------
    def request_stream(self, action: str, note: str = "") -> dict:
        """Arm the confirm box for ``'start'`` or ``'stop'``.

        If the ``require_human_confirm`` setting is OFF, the action is
        executed directly here — useful for CI/smoke runs against the mock,
        but the shipped default stays safe.
        """
        s = self.settings()
        if not s.require_human_confirm:
            return self.execute_stream(action, actor="plugin")
        self.confirm.arm(action, note)
        return {"status": "awaiting_user_confirmation", "action": action,
                "instruction": "The user must type /live confirm to proceed."}

    def execute_stream(self, action: str, actor: str = "user") -> dict:
        try:
            if action == "start":
                res = self.adapter.start_stream()
            elif action == "stop":
                res = self.adapter.stop_stream()
            else:
                return {"ok": False, "error": "unknown_action", "action": action}
            self.audit.record(tool=f"stream_{action}", actor=actor, ok=res.get("ok"))
            return {"ok": True, "action": action, **res}
        except (OBSConnectionError, OBSRequestError) as e:
            self.audit.record(tool=f"stream_{action}", actor=actor, ok=False,
                              error=getattr(e, "kind", None) or "obs_error")
            kind = getattr(e, "kind", "obs_error")
            msg = getattr(e, "message", str(e))
            hint = getattr(e, "hint", "")
            return {"ok": False, "error": kind, "message": msg, "hint": hint}

    # -- build state (previous collection for restore) ------------------
    def load_state(self) -> dict:
        import json
        try:
            return json.loads((data_dir() / "state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save_state(self, **changes: Any) -> None:
        import json
        state = {**self.load_state(), **changes}
        path = data_dir() / "state.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

    # -- misc ----------------------------------------------------------
    def now(self) -> float:
        return time.time()

    def close(self) -> None:
        try:
            self.session.close()
        except Exception:
            pass
