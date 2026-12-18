# Threat model

Status: v1.2.0. A design review of the code, not a penetration test. No live tenant has been tested.

**No High finding is open, but nothing has been run in a real tenant. Do not use this with real member data until the tenant tests in the README are done and your privacy and security officers have reviewed [hipaa-note.md](hipaa-note.md).**

## What we protect
1. Member PHI and PII in email, drafts, logs and reports.
2. The ability to send mail as the health plan.
3. Correct handling of grievances and appeals (regulatory deadlines).
4. The integrity of the audit trail.

## Who we assume can attack
- Anyone who can email the shared mailbox (prompt injection).
- A mistaken or manipulated AI client.
- Someone who obtains an API key, the flow key or the flow URL.
- Someone with file access on the server host.

The AI client is **untrusted**. The staff approver, the tenant admins and the server host are trusted.

## Attack surface

Red boxes are untrusted. Red dashed arrows are attacks, labelled with the finding IDs below.

```mermaid
flowchart TB
  ATT["Sender of email"]:::bad
  THIEF["Holder of a stolen key or flow URL"]:::bad
  LOCAL["Someone with file access on the host"]:::bad

  subgraph untrusted["Untrusted"]
    AI["AI client"]:::bad
  end

  subgraph trusted["Trusted: triage server"]
    API["MCP and REST tools"]
    CB["Approval callback"]
    CHECKS["Triage, search, token and recipient checks"]
    DATA[("state.db, .env, logs")]
  end

  subgraph cloud["Trusted: Microsoft 365 tenant"]
    MAIL["Shared mailbox"]
    SBC["SBC library"]
    CARD["Teams approval card"]
    LIST["Audit list"]
  end

  STAFF(("Approver"))
  MEMBER(("Member"))

  MAIL -->|email body, unmasked| API
  API -->|tool results| AI
  AI -->|drafts, send requests| API
  API --> CHECKS
  CHECKS --> SBC
  CHECKS --> CARD
  CARD --> STAFF
  STAFF -->|decision| CB
  CB --> DATA
  CHECKS --> DATA
  CHECKS -->|approved reply| MEMBER
  DATA --> LIST

  ATT -.->|"prompt injection, evasive wording: F6, F8"| MAIL
  AI -.->|"unsupported claims: see Fixed, F3"| CHECKS
  CHECKS -.->|"wrong plan: F5"| SBC
  CARD -.->|"long email cut off: see Fixed, F2"| STAFF
  THIEF -.->|"forged approval, flooding: F4, F12"| CB
  LOCAL -.->|"tokens, PII, log edits: F9, F10, F11"| DATA

  classDef bad fill:#fde2e2,stroke:#c0392b,color:#000
  linkStyle 12,13,14,15,16,17 stroke:#c0392b,stroke-width:2px
```

## Open findings

| ID | Severity | Finding | Fix |
|---|---|---|---|
| F4 | Medium (was High) | Mitigated, not closed. The callback now needs the flow key **and** a per-draft secret that only the flow receives, and the approver must be on the `approvers` list. Someone who can read the flow's run history or edit the flow still sees those secrets and can approve drafts in flight, and any listed approver name can be claimed by them. | Authenticate the flow with Entra ID; restrict the callback by network; limit who can edit or read the flow. |
| F8 | Medium | AI clients receive email bodies and addresses unmasked. | Use only providers under a BAA; mask what drafting does not need. |
| F9 | Medium | PII masking is regex only and misses names and medical details, in logs, reports and the audit list. | Stop logging free text, or add entity detection. |
| F10 | Medium | `state.db` holds live tokens and approved text unencrypted. An AI agent with shell access on the same host could also read `.env`. | Run the server as a separate user or host; restrict file permissions. |
| F11 | Medium | The local audit log is not tamper-evident, and the list is append-only only if permissions are set by hand. Every entry records the user as `agent`. | Hash-chain entries; pass real caller identity. |
| F12 | Low | No rate limits on any endpoint. One shared key per interface. | Add limits and per-client keys. |

## Fixed

| ID | Was | Fix | What remains |
|---|---|---|---|
| F1 | An approval could be used on another member's email | Token is bound to the email; unknown draft ids cannot be approved | |
| F2 | The approver could not see the member's question | Card shows sender, subject and the first 1,500 characters | Long emails are cut off. The Teams and flow run history now hold this text, so restrict both |
| F3 | Made-up citations were accepted | Citations must exist and every number must appear in a cited page | Does not check that a statement is true, or that a number written as a word is right |
| F4 (partly) | Anyone with the flow key could approve any posted draft under any name | Per-draft decision key, approver list, one decision per draft | Still open at Medium: see the open table |
| F5 | Search covered all SBC files with no notion of the member's plan, so another plan's benefits could be quoted | Each file is listed under one plan in `config/plans.yaml`. The server finds the plan from the email, searches only that plan's files, and rejects a draft that cites any other file. If the plan is unclear nothing is drafted. Search also stems words and weights rare words, so it is less likely to match a wrong page | **The plan is only what the member writes.** A member who names the wrong plan, or one that is not theirs, gets that plan's answer; the approver sees the cited file name and must check it. Enrollment lookup is the real fix. Search is still word-based, not semantic (no embeddings). A PDF missing from `plans.yaml` is ignored. The Teams card shows the source file, not the plan name |
| F6 | Grievance detection was keywords only, so a complaint worded differently was treated as draftable | Optional second check by Claude (`grievance_check`). The rules still run first and are never overridden; the model can only escalate. Its verdict is saved and never undone; if it fails, nothing is drafted or sent | **Off by default.** With it off the gap is still open. The model can miss a grievance or be steered by an injected email, so it lowers the risk and does not remove it. The email text goes to Anthropic. Live evals in `evals/grievance_cases.yaml` have not been run |
| F7 | `post_teams_approval` set an Outlook category even in read-only mode | Tagging now follows read-only mode, including when it is tightened live | In read-only mode emails are not tagged, so the inbox shows no triage labels |

## Controls in place

| Threat | Control | Limit |
|---|---|---|
| AI sends without approval | Single-use, expiring HMAC token, bound to one email, minted only by the callback. The callback needs the flow key, a per-draft secret the AI client never sees, and a listed approver; a draft is decided once | See F4 |
| Text changed after approval | Token is bound to a hash of the text | |
| Reply sent to an outsider | Recipient must be the sender of the email the draft was approved for | |
| Grievance answered by AI | No draft on card, and `send_reply` refuses the category; optional Claude second check can add escalations | Second check is off by default (F6) |
| Injection in an email | No tool can delete mail or add recipients; a human reviews every send with the email beside the draft | |
| Another plan's benefits quoted | Documents are tied to plans; plan comes from the email; citations must come from that plan's files | Member-stated plan only (F5) |
| Reading other mailboxes or sites | One mailbox by Exchange RBAC, `Sites.Selected` | Depends on setup scripts being run correctly |
| Network access to tools | Bearer key on HTTP, localhost bind by default | TLS must be added in front |
| Runaway behaviour | Kill switch (live), read-only default, consent revocation | Turning back on needs a restart |
| Lost audit entries | Local JSONL first, retry and dead-letter for the list | Queued mirror entries are lost on a hard crash |

## Compliance note
This is not a HIPAA compliance statement. Real use needs BAAs with every provider that sees PHI, a risk assessment, a retention policy, and review of grievance handling against the plan's regulatory deadlines.
