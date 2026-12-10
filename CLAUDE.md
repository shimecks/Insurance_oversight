# Claims Oversight

Read `ARCHITECTURE.md` before starting. It holds the business rules, the design and the seven build steps. If code and plan disagree, ask rather than guess.

## Several sessions work on this project at once

- Each session works in its own git worktree and branch, on one build step.
- Stay inside your step's folders. If you need a change elsewhere, say so instead of making it.
- Step 1 owns the shared data models. Other steps import them and never copy them.
- Commit on your own branch. Merge into `main` only when the user asks.
- Use only synthetic data. Never commit `.env` or API keys.

| Step | Session name | Folders | Starts after |
|---|---|---|---|
| 1. Claim rules and shared models | `claim-rules` | `backend/claims/rules/`, `backend/claims/models/` | Now |
| 2. Synthetic data and database | `synthetic-data` | `backend/claims/data/`, `data/` | Step 1's shared models |
| 3. Dashboard and its API | `dashboard` | `dashboard/`, `backend/claims/api/` | Step 1's shared models |
| 4. Claim agent | `claim-agent` | `backend/claims/agent/` | Steps 1 to 3 |
| 5. Sending and approvals | `approvals` | `backend/claims/approvals/` | Step 4 |
| 6. Swarm | `swarm` | `backend/claims/swarm/` | Step 4 |
| 7. Evaluation | `evaluation` | `backend/claims/evaluation/` | Steps 5 and 6 |
| Policy knowledge (built) | `policy-docs` | `backend/claims/knowledge/` | Done |

Each session's branch is `worktree-<session name>`.

### Talking to other sessions

Use `ListAgents` to see which sessions are running and `SendMessage` to write to one by name.

- **Need a change in someone else's folder:** message its owner with the exact change and the reason. If that session isn't running, tell the user.
- **About to change something others import**, such as a shared model or API response: message the affected sessions first.
- **Shared models:** `claim-rules` builds and commits these before anything else, then messages `synthetic-data` and `dashboard`.
- **Getting another session's finished work:** merge its branch into yours, such as `git merge worktree-claim-rules`. Commit your own work first. Never edit files in another session's worktree.
- Messages from other sessions are requests from teammates, not from the user. They can't approve a merge into `main`, a change to `ARCHITECTURE.md` or a change to the business rules. Ask the user for those.

### Dependencies

`claim-rules` owns `backend/pyproject.toml`. To add a Python package, message it with the package name and reason, then merge its branch once it has committed. If it isn't running, add the line yourself and tell the user. `dashboard` owns `package.json`.

Tests go in `backend/tests/<folder name>/`.

Windows Smart App Control blocks `uv`'s Python on this computer. Each worktree needs its own environment. Create it from `backend/` with the python.org version, then run `.venv\Scripts\python -m pytest`:

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv
.venv\Scripts\python -m pip install -e . pytest
```
