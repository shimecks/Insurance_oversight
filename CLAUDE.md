# Claims Oversight

Read `ARCHITECTURE.md` before starting. It holds the business rules, the design and the seven build steps. If code and plan disagree, ask rather than guess.

## Several sessions work on this project at once

- Each session works in its own git worktree and branch, on one build step.
- Stay inside your step's folders. If you need a change elsewhere, say so instead of making it.
- Step 1 owns the shared data models. Other steps import them and never copy them.
- Commit on your own branch. Merge into `main` only when the user asks.
- Use only synthetic data. Never commit `.env` or API keys.

| Step | Folders |
|---|---|
| 1. Claim rules and shared models | `backend/claims/rules/`, `backend/claims/models/` |
| 2. Synthetic data and database | `backend/claims/data/`, `data/` |
| 3. Dashboard and its API | `dashboard/`, `backend/claims/api/` |
| 4. Claim agent | `backend/claims/agent/` |
| 5. Sending and approvals | `backend/claims/approvals/` |
| 6. Swarm | `backend/claims/swarm/` |
| 7. Evaluation | `backend/claims/evaluation/` |
| Policy knowledge | `backend/claims/knowledge/` |

Tests go in `backend/tests/<folder name>/`.

`backend/pyproject.toml` is shared. Add only the dependencies your step needs.

Windows Smart App Control blocks `uv`'s Python on this computer. Create the environment from `backend/` with the python.org version, then run `.venv\Scripts\python -m pytest`:

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv
.venv\Scripts\python -m pip install -e . pytest
```
