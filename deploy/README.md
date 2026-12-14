# Public demo on Fly.io

`Dockerfile` and `fly.toml` at the repo root run the dashboard and the API in one machine. It scales to zero when idle.

- **Data:** a volume at `/data` holds `claims.db`, `runs.db` and the AI spend. A new volume loads the demo dataset. The dashboard's Reset button reloads it without touching the spend.
- **Budget:** `DEMO_SPEND_LIMIT_USD` caps all LLM spend, kept in `/data/demo_spend.json`. Once it is reached, every LLM call raises `DemoBudgetSpent` and the dashboard says the agent is off. A call whose cost the provider doesn't report counts as $0.01. Embedding calls for policy search are not counted; they cost a tiny fraction of a cent.
- **Secrets:** `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `Model`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL`, set with `fly secrets set`.

To raise the budget, change `DEMO_SPEND_LIMIT_USD` and redeploy. To start the meter again, delete `/data/demo_spend.json` with `fly ssh console`.
