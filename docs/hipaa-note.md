# HIPAA note

**This is an engineering note, not legal advice and not a compliance statement.** A health plan using this must
get its privacy and security officers and counsel to review it. Status: v1.2.0, never run against real data.

**Do not use it with real member data until the tenant tests are done and your privacy and security officers have reviewed it. No High finding is open in [threat-model.md](threat-model.md), but F4 is only mitigated.**
This repository must contain sample data only.

## Where member data goes

| Place | What is there | Masked? | Kept how long |
|---|---|---|---|
| Shared mailbox (Microsoft 365) | Emails | no | your mail retention policy |
| **The AI client**: Claude, ChatGPT or Copilot | Email body, sender, subject, drafts, approved text | **no** | the vendor's policy |
| Teams card and Power Automate run history | Sender, subject, up to 1,500 characters of the member's message, the draft | no | Microsoft's retention for flow runs and Teams |
| `state_db` (SQLite file) | Approved reply text, approval tokens, email ids, masked questions | partly | **forever, nothing deletes it** |
| `logs/audit.jsonl` and the SharePoint audit list | Tool, time, approver, inputs and results | masked, see below | **forever** |
| Daily reports (OneDrive) | Counts, email ids, masked unanswered questions | masked | your OneDrive policy |
| Claude API (evals, and `drafter.py`) | Email text with SSNs, phones, emails, dates of birth, addresses and member IDs masked | partly | the vendor's policy |

**Masking is pattern-based.** It catches formatted numbers, emails and addresses. It does not catch names,
diagnoses, medications or free-text descriptions. Treat any log, report or list that quotes a member's words as
containing PHI.

## Agreements to confirm before real use

Not assumed here: check each against the actual contract.

| Service | Question |
|---|---|
| Microsoft 365 (Exchange, SharePoint, Teams, Power Automate, Azure Key Vault) | Is a business associate agreement in place, and are these services in scope? |
| Anthropic (Claude) | Is there a BAA for the product used? The default consumer plan is not the same as an enterprise or API agreement |
| Anthropic, grievance check | With `grievance_check: true` the first 4,000 characters of every draftable email (masked, so names and free text still go) are sent to the model, in addition to the drafter. The same agreement question applies, and the answer is saved in `state.db` with a short reason |
| OpenAI (Custom GPT) | A Custom GPT sends email text to OpenAI. Is there a BAA that covers the plan used? The default plan does not |
| Copilot Studio | Which tenant, which data boundary, which agreement? |
| Hosting for the servers | Who runs the host, and is a BAA needed? |

If a BAA is missing for an AI client, that client must not be pointed at real mail.

## How the design maps to the Security Rule

| Safeguard | In place | Gap |
|---|---|---|
| Access control | One mailbox and named sites only; bearer keys; private approvals channel | Shared keys, no per-user identity (F11, F12); mailbox limit depends on running `Set-MailboxScope.ps1` |
| Audit controls | Every tool call logged with approver; copy in SharePoint | Log is not tamper-evident; list is append-only only if permissions are set by hand |
| Integrity | Reply text is bound to the approved text and email by a signed token | See F4: the flow key can approve any posted draft |
| Person or entity authentication | Entra app with certificate | Approver name comes from the flow; not independently verified |
| Transmission security | Graph and Teams use TLS | The servers need TLS added in front |
| Minimum necessary | Read-only default; recipient limited to the sender | The AI client sees full email bodies (F8) |
| Retention and disposal | None | Nothing is ever deleted |
| Breach response | Audit log supports investigation | No process written for the plan; see the runbook for first steps |

## Decisions the plan must make
1. Which AI clients are allowed, and under which agreements.
2. Retention periods for `state_db`, the audit log, the SharePoint list, reports and flow run history, and a way to
   delete on schedule (not built).
3. Who may approve, how they are trained, and what they check before approving.
4. Who can read the audit list and the approvals channel.
5. Who is told, and how fast, if a wrong email goes out ([runbook](runbook.md)).
6. Whether grievance handling and its regulatory deadlines are met by the supervisor route; this tool only
   routes them and does not track them.
