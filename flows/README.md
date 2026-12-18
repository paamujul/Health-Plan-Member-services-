# Power Automate flow: Teams approval

**Status:** definition and cards written but NOT yet imported or run in a tenant. Expect to fix small
connector-field mismatches on first import. Build or repair it in the flow designer using this guide.

## What it does
1. `post_teams_approval` POSTs the draft to this flow's HTTP URL (`TEAMS_FLOW_URL`).
2. The flow replies `202` immediately, so the MCP tool never blocks on a human.
3. `kind = supervisor_escalation`: posts `card_supervisor.json` (no buttons, no draft) and ends.
4. Otherwise: posts `card_reply_approval.json` with **Post adaptive card and wait for a response**.
   The reviewer can edit the text, then Approve / Edit & approve / Reject.
5. The flow POSTs `{draft_id, decision_key, decision, approver, text, reason}` to `/approval/callback` with header
   `x-flow-key`. `decision_key` is the per-draft secret the flow received in the trigger payload; the server
   refuses a decision without it, from anyone not on the `approvers` list, or on a draft already decided. The server mints the single-use approval token. The flow never sees or makes tokens.

## Build steps
1. Power Automate > My flows > New > Instant cloud flow > trigger **When an HTTP request is received**;
   paste the schema from `approval_flow.json` (`triggers.manual.inputs.schema`).
   Set "Who can trigger" to the narrowest option your tenant allows.
2. Add **Response** (202) straight after the trigger, then the remaining actions from `approval_flow.json`
   (Select, Join, Condition, Teams card actions, HTTP). Paste each card JSON from `flows/card_*.json`
   into the card action's message field.
3. Choose the team and channel. Use a private channel limited to approvers: draft text may contain PHI.
4. Store `flowKey` in an environment variable or Key Vault reference, not as plain text in the flow.
   Set the same value as `FLOW_SHARED_KEY` on the server.
5. Copy the trigger URL (it contains a secret) into `TEAMS_FLOW_URL`. Never commit it.
6. Host the callback over HTTPS: `uvicorn triage_mcp.callback:app`, and set `callbackUrl` in the flow.

## Test (mock backend, no Teams needed)
    curl -X POST $HOST/approval/callback -H "x-flow-key: $FLOW_SHARED_KEY" -H 'Content-Type: application/json' \
      -d '{"draft_id":"<id from post_teams_approval>","decision_key":"<decision_key from the card payload>","decision":"approve","approver":"staff@plan.org","text":"Yes, $30 copay (SBC p.2)."}'
Without `decision_key` the server answers 403, and for a draft id it never issued, 404. Do not log or display the key.

## Card contents
The cards show the member's sender, subject and question, so they contain PHI. Use the `*_json` fields from the
trigger inside the card JSON; they are escaped. Never insert the raw fields.
