"""Wraps every tool: kill switch, read-only mode, approval check, audit."""
from __future__ import annotations

import functools
import os
from dataclasses import dataclass, field, replace
from typing import Callable

from .approval import ApprovalError, ApprovalService
from .audit import AuditLog
from .config import Settings, load_settings
from .policy import PolicyError


class ToolRefused(Exception):
    pass


@dataclass
class Runtime:
    settings: Settings
    audit: AuditLog
    approvals: ApprovalService
    user: str = "agent"
    config_path: str = ""  # when set, the settings file is re-read so the kill switch works without a restart
    _seen: tuple = field(default=(), repr=False)
    events: object = None  # EventStore for the daily report; None = don't record

    def effective(self) -> Settings:
        """Current settings. Editing the config can only TIGHTEN a running server (kill_switch or read_only
        true). Loosening needs a restart, and an unreadable or invalid config fails closed."""
        if not self.config_path:
            return self.settings
        try:
            st = os.stat(self.config_path)
            stamp = (st.st_mtime_ns, st.st_size)
            if stamp != self._seen:
                fresh = load_settings(self.config_path)
                self.settings = replace(self.settings,
                                        kill_switch=self.settings.kill_switch or fresh.kill_switch,
                                        read_only=self.settings.read_only or fresh.read_only)
                self._seen = stamp
        except Exception:  # missing, half-written or invalid file: refuse now, recover when it is fixed
            return replace(self.settings, kill_switch=True)
        return self.settings


def guarded(name: str, *, writes: bool = False, needs_token: bool = False,
            draft_arg: str = "draft_id", text_arg: str = "body") -> Callable:
    """writes: blocked in read_only mode. needs_token: also needs a valid approval token."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(self, **kwargs):
            rt: Runtime = self.rt
            approver = None
            inputs = {k: v for k, v in kwargs.items() if k != "approval_token"}
            try:
                cfg = rt.effective()
                if cfg.kill_switch:
                    raise ToolRefused("kill switch is on; all tools are disabled")
                if writes and cfg.read_only:
                    raise ToolRefused("server is in read-only mode")
                if needs_token:
                    token = kwargs.pop("approval_token", None)
                    if not token:
                        raise ToolRefused("an approval token from the Teams card is required")
                    approver = rt.approvals.consume(
                        token, draft_id=kwargs[draft_arg], text=kwargs[text_arg], message_id=kwargs["message_id"])
                result = fn(self, **kwargs)
            except (ToolRefused, ApprovalError, PolicyError) as e:
                rt.audit.record(user=rt.user, tool=name, inputs=inputs,
                                result="refused", detail=str(e), approver=approver)
                raise
            except Exception as e:
                rt.audit.record(user=rt.user, tool=name, inputs=inputs,
                                result="error", detail=type(e).__name__, approver=approver)
                raise
            rt.audit.record(user=rt.user, tool=name, inputs=inputs,
                            result="ok", approver=approver)
            return result
        return wrapper
    return deco
