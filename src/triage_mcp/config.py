"""Config loading. Invalid config raises; the server refuses to start."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    kill_switch: bool = False
    read_only: bool = True
    mailbox: str = ""
    sharepoint_site: str = ""
    sbc_library: str = ""
    approval_ttl_seconds: int = 900
    audit_log_path: str = "logs/audit.jsonl"
    state_db: str = "logs/state.db"
    ops_site: str = ""  # site holding the audit list and reports (write access); empty = no SharePoint mirror
    audit_list_name: str = "Triage Audit Log"
    min_retrieval_score: float = 0.25
    # Second check for grievances by Claude. Off by default: it sends masked email text to the model vendor.
    # Who may approve a draft, by the email Teams reports for the person who clicked. Empty = anyone the flow
    # names: only for the offline demo. The Graph backend refuses to start with it empty.
    approvers: tuple = ()
    grievance_check: bool = False
    grievance_model: str = "claude-sonnet-5-5"


@dataclass(frozen=True)
class Routing:
    rules: list = field(default_factory=list)
    no_draft_categories: tuple = ()
    supervisor_escalation: tuple = ()
    default_category: str = "benefits_question"
    outlook_tags: dict = field(default_factory=dict)
    categories: tuple = ()


def _load(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text())
    except OSError as e:
        raise ConfigError(f"cannot read {path}: {e}") from e
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must be a YAML mapping")
    return data


def load_settings(path: str | None = None) -> Settings:
    path = Path(path or os.environ.get("TRIAGE_CONFIG", "config/settings.yaml"))
    raw = _load(path)
    unknown = set(raw) - set(Settings.__dataclass_fields__)
    if unknown:
        raise ConfigError(f"unknown settings keys: {sorted(unknown)}")
    for key in ("kill_switch", "read_only"):
        if key in raw and not isinstance(raw[key], bool):
            raise ConfigError(f"{key} must be true or false")
    if "approvers" in raw:
        a = raw["approvers"]
        if not isinstance(a, list) or not all(isinstance(x, str) and "@" in x for x in a):
            raise ConfigError("approvers must be a list of email addresses")
        raw["approvers"] = tuple(sorted({x.strip().lower() for x in a}))
    return Settings(**raw)


def load_routing(config_dir: str | Path = "config") -> Routing:
    d = Path(config_dir)
    r = _load(d / "routing.yaml")
    c = _load(d / "categories.yaml")
    cats = tuple(c.get("categories", []))
    for rule in r.get("rules", []):
        if rule["category"] not in cats:
            raise ConfigError(f"routing rule uses unknown category {rule['category']}")
    return Routing(
        rules=r.get("rules", []),
        no_draft_categories=tuple(r.get("no_draft_categories", [])),
        supervisor_escalation=tuple(r.get("supervisor_escalation", [])),
        default_category=r.get("default_category", "benefits_question"),
        outlook_tags=c.get("outlook_tags", {}),
        categories=cats,
    )
