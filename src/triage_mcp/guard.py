"""Wraps every tool: kill switch, read-only mode, approval check, audit."""
from __future__ import annotations

import functools
from dataclasses import dataclass
from typing import Callable

from .approval import ApprovalError, ApprovalService
from .audit import AuditLog
from .config import Settings
from .policy import PolicyError


class ToolRefused(Exception):
    pass


@dataclass
class Runtime:
    settings: Settings
    audit: AuditLog
    approvals: ApprovalService
    user: str = "agent"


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
                if rt.settings.kill_switch:
                    raise ToolRefused("kill switch is on; all tools are disabled")
                if writes and rt.settings.read_only:
                    raise ToolRefused("server is in read-only mode")
                if needs_token:
                    token = kwargs.pop("approval_token", None)
                    if not token:
                        raise ToolRefused("an approval token from the Teams card is required")
                    approver = rt.approvals.consume(
                        token, draft_id=kwargs[draft_arg], text=kwargs[text_arg])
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
