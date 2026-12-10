# Progress

Each session records its work under its step number from `ARCHITECTURE.md`.

## Step 1. Claim rules and shared models

**Status:** built and committed on `worktree-claim-rules`, not merged into `main`. All 306 tests pass, including the merged `policy-docs` work (December 9, 2026).

### What was built

| Part | Where |
|---|---|
| Shared models: claims, emails, documents, timeline, people, assessments, jobs | `backend/claims/models/` |
| Every limit, the holiday list and the approved templates | `backend/claims/rules/config.yaml` |
| Business days and time zone | `rules/calendar.py` |
| Stage moves, exit needs and who confirms them | `rules/stages.py` |
| Events that restart the stale clock | `rules/updates.py` |
| Appeal and decision deadlines | `rules/deadlines.py` |
| Stale engine: status, reasons and alerts | `rules/stale.py` |
| Who approves each email | `rules/emails.py` |
| Simulated clock, plus job queue and claim lock interfaces | `rules/interfaces.py` |

The job queue and claim lock are interfaces only. Step 6 writes the working versions.

### How to use it

- Import from `claims.models` and `claims.rules`.
- Change a model with `claim.evolve(...)`. Pydantic's `model_copy` skips validation.
- Change a claim's stage only with `move_claim`, and its clock or `waiting_on` only with the functions in `rules/updates.py`.
- `assess` returns the same actions on every check until the claim changes. Skip any action whose `key` is already recorded.
- Call `route_email` again just before sending, because the claim may have changed since the draft was written.

### Choices the plan didn't settle

- The appeal window starts when the decision letter is sent. All of day 60 counts as on time.
- For the 21/45-day decision deadline, the handler is warned 5 days before. If it is missed, the manager is alerted too, except in stage 9.
- Follow-ups in stages 8 to 10 need approval, so an overdue one becomes the handler's task. It can reach the manager, except in stage 9.
- When a team's automatic sending is off, the handler owns its follow-ups.
- Out-of-office replies don't count as a response, so they don't restart the clock.
- Automatic stage moves need 0.85 confidence, which is a placeholder.

### Decided by the user on December 9, 2026

1. **No coverage:** the handler can move a claim from stage 3 straight to stage 8, where it can only be denied.
2. **Appeal after day 60:** it doesn't go to 9b. The handler drafts a reply and the manager approves it.
3. **Automatic answer to "what do you still need?":** a stage 4 claim switches to waiting on the claimant, and the clock doesn't restart. `document_reminder_sent` does this. The claim stays with the handler if the claimant has nothing left to send, or if the handler is already overdue.
4. **Leaving stage 4:** every required document must be verified.

`ARCHITECTURE.md` includes all four.

## Step 2. Synthetic data and database

**Status:** built on `worktree-synthetic-data`. All 386 tests pass, including the work merged from `main` (December 10, 2026).

### What was built

| Part | Where |
|---|---|
| Database tables (SQLite) and the `ClaimStore` that reads and writes them | `backend/claims/data/tables.py`, `store.py` |
| Format of the claim files | `backend/claims/data/scenarios.py` |
| Replay that turns claim histories into records | `backend/claims/data/replay.py` |
| Document generator | `backend/claims/data/documents.py` |
| 5 handlers, 40 claims, 152 documents, 16 new emails and their expected answers | `data/` |

### How to use it

- Run `python -m claims.data load` from `backend/` to create or reset `data/claims.db`. From code, call `load_dataset(path)`.
- Read and write through `ClaimStore`. Other steps write no SQL.
- Save a claim or draft change with `append_event(event, claim, draft)`. All of it is saved together, and a repeated `key` changes nothing, so retries are safe.
- When a handler answers an email, put its ID in the event's `data["answers_email_id"]`. Response times depend on it.
- New emails have no claim ID. Call `mark_email_processed(email_id, claim_id)` once the claim is matched.
- Emails that match no claim are in `list_unmatched_emails()`. When a person picks the claim, call `return_to_inbox(email_id, claim_id)`.
- `data/expected/emails.yaml` holds the right answers for the evaluation. The agent must never read it.

`data/README.md` lists the planted cases and explains how to edit a claim.

### How the data stays correct

- Loading replays each claim through `claims.rules`, so a history that breaks a rule can't load.
- The stale engine creates the past follow-ups and alerts.
- The real document check sets each document's status, except where a handler decided.
- Tests check every claim's starting status and the planted cases.

### Choices the plan didn't settle

- The simulated clock starts on Wednesday, December 9, 2026 at 9:00 a.m. New York time, just before the daily run. That first run has new follow-ups and alerts to send.
- An email with no claim ID goes to human review, even if the sender's address matches a claim.
- Each table row stores the whole model as JSON, so a new model field needs no table change.

### Not covered

- No claim uses the new stage 3 to stage 8 route for a claim without coverage.
- The expected answers were written by the same author as the emails, so someone else should review them before step 7 reports accuracy.
