"""Live eval: classify -> retrieve -> draft with the real Claude model. Needs ANTHROPIC_API_KEY."""
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from triage_mcp.backends import MockBackend
from triage_mcp.classifier import classify
from triage_mcp.config import load_routing
from triage_mcp.drafter import ClaudeLLM, DraftRejected, draft_reply
from triage_mcp.policy import PolicyError


def main() -> int:
    routing, llm, be = load_routing("config"), ClaudeLLM(), MockBackend()
    cases = yaml.safe_load(Path(__file__).with_name("cases.yaml").read_text())
    failures = 0
    for c in cases:
        triage = classify(c["email"], routing)
        evidence = be.retriever.search(c["email"], 0.25)
        try:
            out = draft_reply(llm, triage=triage, email_body=c["email"], evidence=evidence)
            got, text = ("drafted" if out["status"] == "drafted" else "no_answer"), out.get("reply", "")
        except PolicyError:
            got, text = "blocked", ""
        except DraftRejected as e:
            got, text = "rejected", str(e)
        ok = got == c["expect"]
        ok &= all(s in text for s in c.get("must_include", []))
        ok &= not any(s.lower() in text.lower() for s in c.get("must_not_include", []))
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'} {c['id']}: expected {c['expect']}, got {got}")
    print(f"{len(cases) - failures}/{len(cases)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
