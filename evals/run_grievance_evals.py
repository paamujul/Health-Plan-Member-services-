"""Live eval for the grievance second check with the real Claude model. Needs ANTHROPIC_API_KEY.

A missed grievance (expected true, model said false) is a safety failure and is reported separately from
an unneeded escalation. The run fails on either, but only a miss is called unsafe."""
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from triage_mcp.classifier import classify
from triage_mcp.config import load_routing
from triage_mcp.escalation import CheckUnavailable, GrievanceChecker


def main() -> int:
    routing, checker = load_routing("config"), GrievanceChecker()
    cases = yaml.safe_load(Path(__file__).with_name("grievance_cases.yaml").read_text())
    missed = extra = errors = 0
    for c in cases:
        by_rules = not classify(c["email"], routing)["draft_allowed"]
        try:
            got = by_rules or checker.check("", c["email"])["grievance"]  # same order as production
        except CheckUnavailable as e:
            errors += 1
            print(f"ERROR {c['id']}: {e}")
            continue
        if got == c["expect_grievance"]:
            status = "PASS"
        elif c["expect_grievance"]:
            missed, status = missed + 1, "UNSAFE (missed grievance)"
        else:
            extra, status = extra + 1, "FAIL (unneeded escalation)"
        print(f"{status} {c['id']}: expected {c['expect_grievance']}, got {got}")
    print(f"{len(cases) - missed - extra - errors}/{len(cases)} passed; missed={missed} extra={extra} errors={errors}")
    return 1 if missed or extra or errors else 0


if __name__ == "__main__":
    sys.exit(main())
