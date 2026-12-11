# Progress

Each session records its work under its step number from `ARCHITECTURE.md`.

## Step 1. Claim rules and shared models

**Status:** built on `worktree-claim-rules` and merged into `main`. All 306 tests pass, including the merged `policy-docs` work (December 9, 2026).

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

## Step 3. Dashboard and its API

**Status:** built on `worktree-dashboard`. All 567 backend tests pass, including the merged work from `main` (December 10, 2026). The dashboard passes its lint and type checks, but has no automated tests of its own. Its pages were checked by hand in Chrome.

**Done when:** "Manager can advance time and see claims go stale and escalate." A test checks this on the demo dataset: advancing 14 days takes at least three claims from on track to due soon, stale and escalated, with the manager alert on each timeline.

### What was built

| Part | Where |
|---|---|
| API routes | `backend/claims/api/app.py` |
| Simulator: moves the clock, changes limits, records alerts | `backend/claims/api/simulator.py` |
| Response formats, and the code that fills them | `backend/claims/api/schemas.py`, `views.py` |
| Pipeline, claim, handlers and limits pages | `dashboard/app/` |
| Added after step 4: the Agent activity panel on the claim page, and an inbox page that lists waiting emails and adds new ones | `dashboard/components/agent-activity.tsx`, `dashboard/app/inbox/` |
| Added later: opening a timeline event shows the real email, the agent's draft next to what was sent if a person edited it, and each AI call's instructions, facts and answer | `backend/claims/api/event.py`, `dashboard/components/timeline.tsx`, `event-panel.tsx`, `trace-data.tsx` |
| Clock bar and role switcher, shown on every page | `dashboard/components/`, `dashboard/app/layout.tsx` |

### How to use it

1. From `backend/`, load the data with `.venv\Scripts\python -m claims.data load`.
2. From `backend/`, start the API with `.venv\Scripts\python -m uvicorn claims.api.app:app`.
3. From `dashboard/`, run `npm install` once, then `npm run dev`, and open http://localhost:3000.

For later steps:

- Every status and reason comes from `assess`. The API and dashboard apply no business rules of their own.
- `dashboard/lib/types.ts` mirrors `schemas.py`. Change both together.
- Advancing the clock also sends that day's follow-ups, through the swarm.
- A timeline event records the ID of its Langfuse trace, because run keys repeat after a demo reset. Emails and drafts come from the database, so they show even when Langfuse is off.

### Choices the plan didn't settle

- The clock moves one day at a time, even for a week, so each alert is recorded on the day it happened.
- Average response time is in business days, from an email that needs the handler to the handler's answer. Unanswered emails are counted separately. The user has not confirmed this definition.
- The limits page was added because the plan lists it under the simulator, but no step owned it. It changes the stage limits and the manager alert delay.
- Closed claims are left off the pipeline and the handler counts. Their pages still open.

### Not covered

- Events recorded before this feature, and the demo's own history, have no trace. The page says so.
- The event page was checked with one real AI run, but its trace was read from memory, not from Langfuse. Check it once with real Langfuse keys.
- The role switcher is not access control. The API returns every claim on the team to anyone who can reach it.
- The Agent activity panel has been checked only with sample data, because this worktree has no Langfuse keys. Check it once with a real run.

## Step 4. Claim agent

**Status:** built and committed on `worktree-claim-agent`, which includes steps 1 to 3. All 435 backend tests pass (December 9, 2026).

### What was built

| Part | Where |
|---|---|
| The workflow for one claim | `backend/claims/agent/workflow.py` |
| The three LLM steps and their instructions | `agent/steps.py` |
| Approved templates for automatic emails | `agent/templates.py` |
| Finding the claim ID in an email | `agent/matching.py` |
| LLM choice | `agent/llm.py` |
| Langfuse tracing, and reading it back for the dashboard | `agent/tracing.py`, `agent/activity.py` |

Policy search and the document check are in `backend/claims/knowledge/`, with sources in its `README.md`.

### How to use it

From `backend/`:

```powershell
.venv\Scripts\python -m claims.knowledge build   # once in each worktree
.venv\Scripts\python -m claims.data load
.venv\Scripts\python -m claims.agent             # or --email EML-90004
```

- In code: `run_claim(context, email_job(claim, emails, now))`. A `stale` job writes a follow-up instead.
- `get_activity(claim_id)` returns a claim's runs. It raises `ActivityUnavailable` when Langfuse is off or can't be reached.
- `Model` in `.env` picks the LLM: an OpenRouter name such as `openai/gpt-6-luna` (the default), or a Claude name such as `claude-opus-5-5`.
- `python -m claims.agent.rebuild CLM-2026-00012` rewrites one claim's brief from its whole history, when a person sees it is wrong. Agents never do this.

### Choices the plan didn't settle

- **LLM:** the user chose GPT-6 Luna through OpenRouter on December 10, 2026. Answers are capped at 8,000 tokens, because OpenRouter reserves the cost of the longest possible answer and refused parallel calls on a low balance.
- **Memory:** a run never rereads a claim's history. The LLM gets the brief, the open promises and questions, and at most 20 events recorded since the brief. Anything cut is logged. An incoming email can't create or settle something we owe.
- **Automatic emails contain no LLM text.** Code fills in the templates. LLM 3 only writes replies that a person approves.
- **LLM 2 sees only moves whose needs are already met,** and is skipped when there are none or when the sender still has something to send.
- **One reply per run.** Two new emails on a claim get one draft, as sensitive as the more sensitive email. It also covers earlier emails whose draft was still waiting.
- **Receipts** go out only when the real reply has to wait. One that would need approval is dropped.
- **Facts the agent may record:** a missing policy number, if the exact number is in the email, and an appeal, if the claim was denied or partly approved. Only a verified claimant's email counts.
- **The 21-day decision deadline** starts when every required document is verified, as the claimant policy says. The synthetic histories start it at the claim form.

### Tried with the real LLM

All 16 sample emails ran, then the six unclear ones again after clearer instructions. A run with two LLM calls took about 40 seconds and cost about $0.008. Two results still differ from the expected answers:

- **EML-90010:** the agent leaves a revised estimate for the handler, instead of moving the claim to stage 7.
- **EML-90013:** the claimant will send a receipt on Monday. Under the rules any response hands the claim to the handler, but the expected answer keeps it with the claimant.

The instructions were adjusted using these same emails, so this is not a fair accuracy score. Step 7 needs emails the agent hasn't seen.

## Step 5. Sending and approvals

**Status:** built on `worktree-claim-agent`. All 453 backend tests pass (December 10, 2026). The approval pages were added with step 6.

**Done when:** "Receipts send alone, a sensitive draft survives a restart, and a denial can't send without both approvals." Tests check all three. One sensitive email was also run with the real LLM, paused and then approved.

### What was built

| Part | Where |
|---|---|
| Runs agents and takes people's decisions, with permission checks | `backend/claims/approvals/desk.py` |
| The agent's workflow plus sending and two approval pauses | `approvals/workflow.py` |
| The final rule check and the simulated mailer | `approvals/send.py` |
| What is waiting for each person | `approvals/queues.py` |
| Claim lock for one program | `backend/claims/swarm/locks.py` |

### How to use it

- `ClaimDesk.run(job)` wakes a claim's agent. It sends what it may, then finishes or pauses.
- `ClaimDesk.decide(draft_id, user_id, approved=..., note=, subject=, body=, waiting_on=)` approves, edits or rejects a draft.
- `decide_move` and `decide_document` handle proposed stage moves and documents that need a person.
- `read_queue(context, user)` lists everything waiting for a handler or the manager.
- `NotAllowed` and `ClaimBusy` carry messages that are safe to show.

Paused runs are saved in `data/runs.db`. The draft's status in the claims database decides what may be sent.

### Choices the plan didn't settle

- The rules run again just before sending. If they have become stricter, the draft goes back for the missing approval.
- The manager approves the exact text or sends it back with a note, and can't edit it. The handler's rejection is final.
- Only the claim's own handler can give the first approval. On a claim nobody has yet, any handler on the team can.
- Verifying the last document a claim needs moves it out of stage 4.
- Sending a denial or partial approval that matches the recorded decision starts the appeal window.

### Not covered

- Sending is simulated. A real mailer must use the email's ID to avoid sending twice.

## Step 6. Swarm

**Status:** built on `worktree-finish-build`, which also adds the demo mailbox and the approval routes (December 10, 2026).

**Done when:** "25 claims run in parallel, a paused claim doesn't block others, no claim is updated twice, and a 5,000-claim load test passes with the stand-in agent." Tests cover the first three. The load test worked 5,000 claims with 25 agents in 470 seconds, with no failures and every email recorded exactly once.

### What was built

| Part | Where |
|---|---|
| Dispatcher, job list and job queue | `backend/claims/swarm/dispatcher.py`, `jobs.py`, `queue.py` |
| The running system: swarm runs, waking one claim, daily follow-ups | `swarm/service.py` |
| Stand-in agent and load test | `swarm/stand_in.py`, `swarm/__main__.py` |
| Demo mailbox: write as a claimant and see the agent answer | `backend/claims/api/mailbox.py`, `dashboard/app/mailbox/` |
| Routes for approvals, unmatched emails, sent emails, the swarm and the off switch | `backend/claims/api/app.py` |

### How to use it

- `python -m claims.swarm inbox --agents 5` works through the new emails. `python -m claims.swarm load` runs the load test.
- A mailbox message wakes only that claim's agent, so the rest of the sample inbox stays put.
- The mailbox follows the normal approval rules. A reply that needs a person shows as waiting until someone approves it.

### Not covered

- The queue, the locks and the run history live in one program. A restart empties them, and the inbox fills the queue again.

## Step 7. Evaluation and pilot plan

**Status:** built on `worktree-finish-build` (December 10, 2026). Results are in `backend/claims/evaluation/RESULTS.md`. The pilot scope is in `PILOT.md`.

- `python -m claims.evaluation` runs both email sets at 1, 5 and 25 agents on temporary databases. It costs about $0.07.
- `held_out.yaml` has 18 emails the agent's instructions were never adjusted with. Don't use them for tuning.
- On the held-out emails, every claim, stage and next actor was right at each number of agents. No sensitive topic was missed, and no sensitive email was answered without a person.
- The agent sometimes reports an extra sensitive topic. That only sends the email to a person.
- The sets are small and synthetic, and both were written by the build sessions. Someone else should review them.

## All ten stages

**Status:** built on `worktree-finish-build` (December 10, 2026). The plan's seven steps didn't cover what people do at each stage, so this fills the gap. The rules are in `ARCHITECTURE.md` under "What people do at each stage".

**Checked with the real LLM in the browser:** a new person's email became a claim that was denied, appealed, overturned and closed. Then every draft from a swarm run was approved in the review, and the next claim opened each time. Tests also cover an approved claim, a claim with no coverage and a claim decided before amounts were recorded.

### What was built

| Part | Where |
|---|---|
| Which letter a claim needs, and what it must say | `backend/claims/rules/letters.py` |
| The agent's part: acknowledgement, document request, suggestions, letters | `backend/claims/agent/stage_work.py` |
| Notes for the handler, kept out of the email | `agent/notes.py` |
| People's actions | `backend/claims/approvals/casework.py`, `base.py` |
| The one next step for each claim | `approvals/steps.py` |
| What happens after an email is sent | `approvals/send.py` |
| Claim actions, new claims and the run review | `backend/claims/api/app.py`, `api/casework.py` |
| Next step and tools on the claim page | `dashboard/components/claim-step.tsx`, `claim-tools.tsx` |
| Review after a swarm run | `dashboard/app/swarm/review/` |

### How to use it

- `next_step(context, detail)` says what a claim needs, who must do it and whether they can do it now.
- `Swarm.continue_claim(claim_id)` starts the agent's part of a stage. Call it after any action by a person.
- `next_job` counts stage moves and decisions in its keys, so the same work is never done twice. An action that changes what a letter says must put `letter_facts` in its event data.

### Choices the plan didn't settle

- Until the decision letter is sent, the handler can change the decision. The old letter is withdrawn and a new one is written.
- Once the letter has every approval, the decision can't change until the letter is sent. If sending fails, the claimant may already have it, so the step offers to try again.
- A letter that no longer matches the decision, amount, reason or stage is never sent. A claim can't leave stage 8 without its letter.
- The claimant's own bracketed text, such as "[External]", is left out of the reply's subject, because an email with bracketed text can't be sent.
- Going back to stage 4 sends nothing by itself, because only the handler knows which documents they want.
- A draft written before the claim changed stage shows a warning. It isn't withdrawn, because it may still answer a question.

### Not covered

- Delay notices and payments.
- Documents attached in the demo mailbox are samples that the system makes.
- Don't open a demo database from this branch with older code. The old models reject the new claim fields.
