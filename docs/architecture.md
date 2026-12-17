# Architecture

Status: v1.1.1. Runs end to end in mock mode. Microsoft 365 connections are not yet verified against a live tenant.

## Components

```mermaid
flowchart LR
  subgraph clients["AI clients (untrusted)"]
    C[Claude skill]
    G[Custom GPT]
    P["Copilot Studio (planned)"]
  end

  subgraph server["Triage server (trust boundary)"]
    MCP["MCP server: stdio, or HTTP + bearer key"]
    REST["REST facade: bearer key"]
    CB["/approval/callback: flow key"]
    GUARD["Guard: kill switch, read-only, token, audit"]
    TOOLS["Tools, policy, keyword triage"]
    STATE[("state.db: decisions, used tokens, drafts, gaps")]
    LOG[("audit.jsonl")]
    REP[triage-report]
  end

  subgraph m365["Microsoft 365"]
    MAIL[Shared mailbox]
    SBC[SBC library]
    FLOW[Power Automate flow]
    TEAMS[Private Teams channel]
    LIST[Audit list]
    DRIVE[Reports folder]
  end

  STAFF((Staff approver))

  C --> MCP
  P -.-> MCP
  G --> REST
  MCP --> GUARD
  REST --> GUARD
  GUARD --> TOOLS
  GUARD --> LOG
  GUARD <--> STATE
  TOOLS <--> STATE
  TOOLS <--> MAIL
  TOOLS --> SBC
  TOOLS -- draft card --> FLOW
  FLOW --> TEAMS
  STAFF -- approve / edit / reject --> TEAMS
  FLOW -- decision --> CB
  CB --> STATE
  LOG -. background mirror .-> LIST
  REP --> MAIL
  REP --> STATE
  REP -- via guarded save --> DRIVE
```

## Approval sequence

```mermaid
sequenceDiagram
  participant A as AI client
  participant S as Triage server
  participant F as Flow and Teams
  participant H as Staff
  A->>S: get_email
  S-->>A: email and triage category
  A->>S: search_sharepoint_docs
  S-->>A: passages with page numbers
  A->>S: post_teams_approval (draft, citations)
  S->>F: card
  F->>H: review
  H->>F: approve or edit
  F->>S: callback (flow key, approver, final text)
  S->>S: mint single-use token bound to email, draft id and text
  A->>S: check_approval
  S-->>A: approved text and token
  A->>S: send_reply
  S->>S: check token, sender, category
  S-->>A: sent
```

Grievances take a different path: `post_teams_approval` forces a supervisor card with no draft.

## Code map

| Concern | Modules in `src/triage_mcp/` |
|---|---|
| Entry points | `server.py`, `rest.py`, `callback.py`, `report.py` |
| Guards and hard rules | `guard.py`, `policy.py`, `approval.py`, `http_auth.py` |
| Tools and triage | `tools.py`, `classifier.py` |
| Microsoft 365 and mock | `graph_backend.py`, `backends.py` |
| Retrieval and drafting | `rag.py`, `drafter.py` |
| Logging and data | `audit.py`, `audit_sink.py`, `pii.py`, `events.py` |

The AI client writes drafts itself. `post_teams_approval` checks their citations and figures with `verify_citations` from `drafter.py`; drafting with Claude from the server is used by the evals only.

See [threat-model.md](threat-model.md) for what is and is not protected.
