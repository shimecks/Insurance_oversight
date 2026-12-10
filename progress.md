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
