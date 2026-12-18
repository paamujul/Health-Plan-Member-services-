"""Which plan a member is on, and which documents may be quoted to them (finding F5).

The plan is found from the email itself. That is only what the member says, not a check against
enrollment, so the approver still reviews the cited document. When the plan cannot be told apart
(none named, or two named) and more than one plan exists, resolve() returns None and callers refuse to
draft. Nothing here ever falls back to "all documents" once a plan file is loaded."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from .config import ConfigError


def _norm(s: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", s.lower()))


@dataclass(frozen=True)
class Plan:
    id: str
    name: str
    aliases: tuple = ()
    documents: frozenset | None = None  # None only for the implicit "everything" plan used without a plan file


class PlanCatalog:
    def __init__(self, plans: list[Plan]):
        if not plans:
            raise ConfigError("at least one plan is required")
        ids, aliases, docs = set(), {}, {}
        for p in plans:
            if p.id in ids:
                raise ConfigError(f"duplicate plan id {p.id}")
            ids.add(p.id)
            for a in self._names(p):
                if aliases.setdefault(a, p.id) != p.id:
                    raise ConfigError(f"alias '{a}' belongs to both {aliases[a]} and {p.id}")
            for d in p.documents or ():
                if docs.setdefault(d, p.id) != p.id:
                    raise ConfigError(f"document {d} is listed under both {docs[d]} and {p.id}")
        self.plans = list(plans)
        self._patterns = [(p, [re.compile(rf"(?<![a-z0-9]){re.escape(a)}(?![a-z0-9])") for a in self._names(p)])
                          for p in plans]

    @staticmethod
    def _names(p: Plan) -> list[str]:
        return sorted({_norm(p.name), *(_norm(x) for x in p.aliases)} - {""})

    @classmethod
    def everything(cls) -> PlanCatalog:
        """No plan file: one implicit plan holding every document. For tests and the offline demo only;
        build_tools() always loads the real file."""
        return cls([Plan("all", "all documents")])

    def resolve(self, text: str) -> Plan | None:
        if len(self.plans) == 1:
            return self.plans[0]
        t = _norm(text)
        found = {p.id: p for p, pats in self._patterns if any(r.search(t) for r in pats)}
        return next(iter(found.values())) if len(found) == 1 else None

    def without_plan_names(self, text: str) -> str:
        """The text with every plan name and alias removed. The plan is chosen separately, and a name like
        'Silver PPO' appears in no benefit page, so left in it would only lower every search score."""
        t = _norm(text)
        for _, pats in self._patterns:
            for r in pats:
                t = r.sub(" ", t)
        return " ".join(t.split())

    def get(self, plan_id: str) -> Plan | None:
        return next((p for p in self.plans if p.id == plan_id), None)

    def names(self) -> list[str]:
        return [p.name for p in self.plans]


def load_plans(config_dir: str | Path = "config") -> PlanCatalog:
    path = Path(config_dir) / "plans.yaml"
    try:
        raw = yaml.safe_load(path.read_text())
    except OSError as e:
        raise ConfigError(f"cannot read {path}: {e}") from e
    if not isinstance(raw, dict) or not isinstance(raw.get("plans"), list):
        raise ConfigError(f"{path} must contain a 'plans' list")
    plans = []
    for item in raw["plans"]:
        try:
            docs = frozenset(item["documents"])
            if not docs:
                raise ConfigError(f"plan {item['id']} lists no documents")
            plans.append(Plan(str(item["id"]), str(item["name"]), tuple(item.get("aliases", [])), docs))
        except (KeyError, TypeError) as e:
            raise ConfigError(f"{path}: each plan needs id, name and documents ({e})") from e
    return PlanCatalog(plans)
