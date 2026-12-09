# Custom GPT setup
1. Run: `uvicorn triage_mcp.rest:app --host 0.0.0.0 --port 8000` behind HTTPS. Set `PUBLIC_URL`, `GPT_API_KEY`,
   `FLOW_SHARED_KEY`, `TRIAGE_APPROVAL_SECRET`.
2. Export the spec: `python -c "import json; from triage_mcp.rest import app; print(json.dumps(app.openapi()))" > clients/gpt/openapi.json`
3. ChatGPT > Create GPT > Configure > Actions > import `openapi.json`. Authentication: API Key, Auth Type Bearer, paste `GPT_API_KEY`.
4. Paste `instructions.md` into the GPT instructions.
5. A privacy policy URL is required by ChatGPT. Do not point a GPT at real PHI unless your OpenAI agreement
   covers it (a BAA); the default plan does not. Test with mock data.
