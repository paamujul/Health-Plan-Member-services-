"""Daily inbox report: volume by category, drafts waiting on approval, questions the documents could not
answer, and grievances escalated to a supervisor.

    triage-report [--date YYYY-MM-DD] [--dry-run]

Defaults to yesterday (UTC), the last complete day. Saving goes through the guarded
save_report_to_onedrive tool, so the kill switch, read-only mode and audit log all apply."""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from .guard import ToolRefused
from .pii import mask_text
from .tools import Tools

GRIEVANCE_WINDOW_DAYS = 30


def _safe(text: str, limit: int = 120) -> str:
    """Email-derived text goes into Markdown: one line, no markup, no links, masked."""
    text = re.sub(r"[\[\]()<>`*_#|!]", " ", mask_text(text))
    text = re.sub(r"(?i)\bhttps?://\S+", "[link removed]", text)
    return " ".join(text.split())[:limit]


def _age(created: str, now: datetime) -> str:
    hours = int((now - datetime.fromisoformat(created)).total_seconds() // 3600)
    return f"{hours}h" if hours < 48 else f"{hours // 24}d"


def build_report(tools: Tools, day: date, now: datetime | None = None) -> str:
    rt = tools.rt
    if rt.effective().kill_switch:
        raise ToolRefused("kill switch is on; no report")
    now = now or datetime.now(timezone.utc)
    start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    end = start + timedelta(days=1)

    mail = tools.backend.list_received(start.strftime("%Y-%m-%dT%H:%M:%SZ"), end.strftime("%Y-%m-%dT%H:%M:%SZ"))
    # check=False: the report reads saved second-check verdicts but never calls the model itself.
    counts = Counter(tools._triage(m, check=False)["category"] for m in mail)
    rt.audit.record(user=rt.user, tool="daily_report", inputs={"date": day.isoformat()},
                    result="ok", detail=f"read {len(mail)} messages")

    pending = [d for d in rt.events.drafts("reply_approval")
               if rt.approvals.get_decision(d["draft_id"])["status"] == "pending"]
    since = (end - timedelta(days=GRIEVANCE_WINDOW_DAYS)).isoformat()
    grievances = [d for d in rt.events.drafts("supervisor_escalation") if since <= d["created"] < end.isoformat()]
    gaps = Counter(_safe(q.lower()) for q in rt.events.gaps(start.isoformat(), end.isoformat()))

    lines = [f"# Member inbox report: {day.isoformat()} (UTC)", "",
             f"Generated {now.strftime('%Y-%m-%d %H:%M')} UTC", "",
             "## Volume by category", "", "| Category | Emails |", "|---|---|"]
    lines += [f"| {c} | {counts.get(c, 0)} |" for c in tools.routing.categories]
    lines += [f"| **Total** | **{len(mail)}** |", "",
              f"## Waiting on approval ({len(pending)})", ""]
    lines += [f"- draft `{d['draft_id']}` for message `{d['message_id']}`, {d['category']}, "
              f"waiting {_age(d['created'], now)}" for d in pending] or ["None."]
    lines += ["", f"## Grievances escalated, last {GRIEVANCE_WINDOW_DAYS} days ({len(grievances)})", "",
              "Resolution is not tracked here. Confirm each one in the supervisor's queue.", ""]
    lines += [f"- message `{d['message_id']}`, escalated {d['created'][:10]}, {_age(d['created'], now)} ago"
              for d in grievances] or ["None."]
    lines += ["", f"## Questions the documents could not answer ({sum(gaps.values())})", ""]
    lines += [f"- {q} (x{n})" for q, n in gaps.most_common()] or ["None."]
    return "\n".join(lines) + "\n"


def run(tools: Tools, day: date, dry_run: bool = False) -> str:
    """Build the report and save it. Returns the saved path, or "" if it was only printed."""
    report = build_report(tools, day)
    if dry_run or tools.rt.effective().read_only:
        print(report)
        print("Not saved: " + ("dry run" if dry_run else "server is in read-only mode"), file=sys.stderr)
        return ""
    path = tools.save_report_to_onedrive(date=day.isoformat(), content=report)["path"]
    print(f"Saved {path}", file=sys.stderr)
    return path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="triage-report", description="Build the daily inbox report.")
    p.add_argument("--date", type=date.fromisoformat, help="UTC day, default yesterday")
    p.add_argument("--dry-run", action="store_true", help="print only; do not save")
    args = p.parse_args(argv)

    from .runtime import build_tools
    tools, _ = build_tools()
    try:
        run(tools, args.date or (datetime.now(timezone.utc).date() - timedelta(days=1)), args.dry_run)
    except ToolRefused as e:
        print(f"Refused: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
