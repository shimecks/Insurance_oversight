# Claims Oversight: Architecture Plan

Helps a claims manager see whether five auto-claims handlers are on top of every claim. The system reads claim emails, tracks each claim through 10 stages, flags claims that have gone quiet, sends routine receipts and follow-ups, and drafts sensitive emails for approval.

Status: policy documents and search are built. Nothing else is. Local demo first, then a pilot for a real team. All data is synthetic.

## Decisions

| Topic | Decision |
|---|---|
| Claim types | Auto only |
| Scale | 1,500 new claims a day across many teams. Demo and first pilot cover one team: one manager, five handlers. |
| Agent design | A dispatcher with no LLM runs a swarm of identical claim agents in parallel, one per claim. An agent sleeps until code wakes it, and its context is stored under the claim ID. Each agent is a fixed LangGraph workflow with three LLM steps. |
| Stage moves | AI proposes. Handler confirms moves into stages 8, 9 and 10. Others are automatic at high confidence. |
| Email sending | Receipts, document reminders and no-response follow-ups send automatically. Everything else needs the handler. Denials and appeal replies also need the manager. |
| Waiting on claimant | Same limit as the stage. No contact by then flags the claim, and the agent sends a follow-up. |
| Appeal | 60 calendar days to file, then 60 calendar days to resolve |
| Alerts | Handler when stale. Manager whenever a handler lets a follow-up sit for 2 business days. |
| Alerts in stage 9 | Manager is not alerted before the appeal deadline |
| Partial approvals | Can be appealed, so they follow the denial path |
| Documents | All PDFs in real life. The client's existing system extracts them, so the demo uses JSON in place of its output. |
| LLM | GPT-6 Luna through OpenRouter (`openai/gpt-6-luna`), with the model set in `.env` |
| Policy search | Policy documents are chunked and embedded with OpenAI `text-embedding-3-small` |
| Tracing | Langfuse Cloud, synthetic data only |

## Stages

Limits live in config and are placeholders, not regulatory advice. The client must check them against state claim-handling rules before the pilot.

| # | Stage | Follow-up limit | Needed to leave the stage |
|---|---|---|---|
| 1 | Submitted | 3 business days | Claim ID, policy number, loss date |
| 2 | Acknowledged and assigned | 3 business days | Handler assigned, acknowledgement sent |
| 3 | Coverage verification | 3 business days | Policy active on loss date, coverage confirmed |
| 4 | Document collection | 5 business days | Every required document received and verified |
| 5 | Investigation | 7 business days | Liability finding recorded |
| 6 | Damage assessment | 10 business days | Estimate or appraisal received |
| 7 | Evaluation and reserve | 10 business days | Recommended amount recorded |
| 8 | Initial decision | 14 business days | Approved, partially approved or denied, confirmed by handler |
| 9a | Appeal: filing window | 60-calendar-day deadline | Appeal filed, or window expires |
| 9b | Appeal: resolution | 60-calendar-day deadline, plus 14-business-day follow-up | Decision upheld or overturned |
| 10 | Final approval or denial | 14 business days | Final letter sent, then closed |

Allowed moves:

- Forward one stage at a time.
- Back to stage 4 from 5, 6 or 7 when more documents are needed.
- From 3 straight to 8 when the policy was not active or the loss is not covered. The handler confirms the move, and the claim can only be denied.
- From 8: approved goes to 10. Denied or partially approved goes to 9a.
- From 9a: an appeal goes to 9b. An expired window goes to 10, and the stage 8 decision becomes final.
- An appeal that arrives after the window does not go to 9b. The handler drafts a reply and the manager approves it.
- From 9b: always to 10.

## Stale engine

Plain code with no LLM, so every flag can be explained and tested.

Each claim stores `waiting_on` (handler, claimant or third party) and `clock_started_at`. The clock restarts only when:

1. The claim enters a new stage.
2. The handler takes meaningful action: an approved email is sent, or a substantive note is logged.
3. The agent sends an automatic follow-up while the claim is waiting on the claimant or a third party.
4. The party we are waiting on responds. `waiting_on` then becomes handler.

An email that arrives while the claim is already waiting on the handler does **not** restart the clock. Neither does an automatic receipt. Otherwise a neglected claim would look healthy.

In stage 4, an automatic answer to "what do you still need?" changes `waiting_on` to claimant but does not restart the clock. The claim stays with the handler if the claimant has nothing left to send, or if the handler is already overdue.

| Status | When | Effect |
|---|---|---|
| On track | Under 75% of limit | None |
| Due soon | 75% of limit | Dashboard color only |
| Stale, waiting on claimant or third party | Limit passed | Agent sends a follow-up automatically |
| Stale, waiting on handler | Limit passed | Handler alerted, next email drafted |
| Escalated | Task sits with the handler for 2 business days | Manager alerted, except in stage 9 |

Extra rules:

- After 3 unanswered automatic follow-ups, the agent stops and gives the handler a task, such as calling the claimant. The usual 2-day manager alert applies. Otherwise the agent could email a silent claimant for months with no person noticing.
- Stage 9a has no stale clock, because we don't chase claimants to file an appeal.
- Appeal deadlines are separate from the stale clock and never reset. Stage 9b warns the handler 14 and 5 days before the deadline. The manager is alerted only if the deadline is missed, though overdue claims still show on the dashboard.
- Business days skip weekends and a configurable holiday list.

## What people do at each stage

The agent prepares the work. A person records every finding, and the claim moves on when the rules allow it.

| # | Person's step | What the agent does |
|---|---|---|
| New | Confirm that an email with no claim starts a new one | Fills in the form from the email |
| 1 | Manager assigns a handler. The system proposes the handler with the fewest open claims. | Reads the first email |
| 2 | Handler approves the acknowledgement | Writes it from a template |
| 3 | Handler records whether the policy was active and covers the loss | Suggests an answer with evidence |
| 4 | Handler checks documents the system isn't sure about | Asks for documents and checks what arrives |
| 5 | Handler records the liability finding | Suggests a finding with evidence |
| 6 | Handler confirms the damage once an estimate or appraisal is in | |
| 7 | Handler records the recommended amount | Suggests an amount with evidence |
| 8 | Handler approves, partly approves or denies | Makes no suggestion. Writes the letter once the handler has decided. |
| 9b | Handler recommends an outcome, manager decides | Makes no suggestion |
| 10 | Handler approves the final letter, and the manager too after a denial, partial approval or appeal | Writes the letter. Sending it closes the claim. |

- A handler can approve a claim for any amount. Only denials, partial approvals and appeals need the manager.
- If an appeal overturns the decision, the handler gives a new amount. The old amount and reason are never reused.
- Code gives the LLM the outcome, the amount and the reason for a letter. No letter is written while one of them is missing.
- Only the official letter starts the appeal window or closes a claim, and only once it is really sent.
- Handlers can also write their own emails and log calls or notes. Their emails follow the same approval rules. Both restart the follow-up clock.
- The manager can give a claim to another handler at any time. That doesn't restart the clock.

## Email approval

**Every email waits for a person by default.** Each team starts with automatic sending off, so every email the agent writes appears on the claim page for the handler to edit and send. A plain receipt isn't written at all, because the handler's reply shows we got the email, and a claimant who goes quiet raises an alert for the handler instead of an automatic follow-up. The manager can turn automatic sending on for the team on the Sent page. The table below is what happens then.

| Email | Who approves |
|---|---|
| Receipt for an email or document | Nobody, sends automatically |
| Reminder for a missing document, or an answer to "what do you still need?" | Nobody, sends automatically |
| Follow-up after no response | Nobody, sends automatically |
| Anything about coverage, fault, amounts, injuries, complaints or lawyers | Handler |
| Approval or payment | Handler |
| Denial, partial approval, any appeal email (including a reply to a late appeal) | Handler, then manager |
| Anything else, or anything the system is unsure about | Handler |

Code decides who approves, not the LLM. An email sends automatically only when all of these are true:

- It is one of the three automatic types and uses an approved template. The LLM fills in only checked details, such as the name and missing documents.
- The incoming email raises nothing sensitive. If it does, a plain receipt can still go out, but the reply goes to the handler.
- The claim is not in stage 8, 9 or 10.
- The recipient is already a verified contact on the claim.

**Notes for the handler stay out of the email.** When the agent doesn't know something, it writes a separate note that only the handler and the manager see. An email that still has text in square brackets can't be approved or sent.

Limits: no replies to out-of-office or other automated emails, at most one receipt per claim per day, and an off switch for each team. Every automatic email is recorded in the timeline.

## Swarm

Claims are worked in parallel using the dispatcher pattern from Ed Donner's [Week 2 Day 4 lab](https://github.com/ed-donner/undercover/blob/f29133865bad645386eed3a8c20bec6ac8f27b75/labs/week2day4.ipynb).

```
                        +-> claim agent: CLM-00012 --+
new emails  -> group by +-> claim agent: CLM-00041 --+-> run summary
stale claims   claim    +-> claim agent: CLM-00077 --+
                        +-> ... up to max_concurrency
```

The dispatcher is a small LangGraph graph with no LLM. It lists the claims that need work and uses `Send` to start one claim agent for each. `max_concurrency` caps how many run at once: 5 by default, 25 as a test setting.

Rules that keep parallel work safe:

- **One agent per claim.** A claim's new emails go to the same agent, in order. Two agents never update one claim at once, even across overlapping runs.
- **Each claim agent has its own thread.** The dispatcher only starts agents and never waits for approvals. On a shared thread, one draft awaiting approval would pause the whole run. The lab makes the same point about its production version.
- **Retries are safe.** A `RetryPolicy` handles rate limits and timeouts. Emails, stage moves and sends each have a unique key, so a retry can't apply one twice.
- **One failure doesn't stop the run.** A claim that still fails after its retries goes to human review.

The stale engine needs no swarm. It checks every claim in one quick pass, and only newly stale claims go to agents.

The swarm improves speed, not accuracy. Its ceiling is set by the LLM provider's rate limits and the database's connections.

### Agent lifecycle

One claim has one agent for its whole life, which can be 8 months. The agent is not a running program. Code wakes it when an email with its claim ID arrives or its claim goes stale. A worker loads that claim's context, does the work, saves and stops. A sleeping agent costs only storage.

### Growing to enterprise scale

At 1,500 new claims a day there could be up to about 260,000 open claims if every claim takes 8 months, and far fewer if most close sooner. With an assumed 30 wake-ups per claim at 20 seconds each, that is about 45,000 wake-ups a day, or about 30 agents awake at once over an 8-hour day. Both inputs must be measured.

| Part | Demo | Enterprise |
|---|---|---|
| Starting agents | LangGraph dispatcher in one program | Durable job queue with many workers |
| One agent per claim | Lock within one program | Database lock per claim |
| Rate limits | Retries | Shared limit across workers, urgent claims first |
| Saved agent state | Kept | Cleaned up after each run, audit trail kept |
| Access | One team | Every claim has a team, and managers see only their own |

The job queue and claim lock sit behind interfaces from step 1, and every claim has a `team_id`, so growth does not require rewriting the agent.

## Claim agent workflow

```
EMAIL RUN
 new emails
  -> match claim ID (code) -------- no match --> human review queue
  -> DISPATCHER: one claim agent per claim, in parallel
  -> load claim brief + documents (code)
  -> understand email (LLM 1): facts, intent, who acts next
  -> propose stage (LLM 2): stage, evidence, confidence
  -> validate (code): allowed move? exit needs met? confidence high enough?
       -> automatic | handler confirms | human review
  -> update claim, timeline, clock, brief (code)
  -> draft reply (LLM 3)
  -> email approval rules (code)
       routine   -> send
       sensitive -> PAUSE: handler approves, edits or rejects
                 -> PAUSE: manager approves (denials, partial approvals, appeals)
                 -> send
  -> save and sleep

DAILY RUN
 clock tick -> stale engine (code) -> newly stale? -> DISPATCHER -> LLM 3 writes follow-up -> same approval rules
```

Safeguards:

- **Automatic moves need high confidence and met exit needs.** LLM confidence alone isn't reliable.
- **Email text is untrusted.** LLM steps return structured proposals and have no tools, so an email can't instruct the system to approve a claim.
- **New email during a pending draft** marks that draft outdated and creates a fresh one.

### When to add specialist agents

Add a router with specialist subgraphs if injury or property claims join, or if tests show one prompt can't handle different stages well. The stages, stale engine and approvals would stay the same.

## Memory

| Layer | Holds | Where |
|---|---|---|
| Claim record | Stage, handler, clocks, `waiting_on`. Source of truth. | Database |
| Timeline | Every email, document, stage move, alert and approval. Append-only audit trail. | Database |
| Claim brief | Short rolling summary, rebuilt from the timeline if wrong | Database |
| Open items | Promises and questions nobody has settled yet, each with who owes it and the email it came from | Database |
| Paused runs | Workflow state while awaiting approval | LangGraph checkpointer |
| Shared knowledge | Handler tone, templates | LangGraph Store |

**What the agent reads on each run.** It knows the claim without reading its whole history again. Each run loads the claim record, the brief, the open items, the documents, and only the emails and events that are new since the last run. The size stays about the same however long the claim runs. At the end, the agent updates the brief and the open items for the next run.

Findings such as liability and the recommended amount are kept out of what the reply-writing step reads, so a reply can't reveal them.

The LangGraph `thread_id` is `claim_id:run_id`, one thread per claim per dispatcher run. With a single permanent thread per claim, a new email could collide with a draft still awaiting approval. Continuity comes from the claim record, timeline and brief, which load at the start of every run.

## Policy knowledge

Policy documents tell the agent what a claim needs and how claimants should send it. They live in `backend/claims/knowledge/`.

To answer "what do you still need?":

1. Code lists the documents required for the claim's circumstances, such as a collision or a financed vehicle.
2. Code compares that list with the documents received **and verified**.
3. The reply asks for missing and rejected documents. Documents still being checked are mentioned as received, so nobody is asked to send one twice.
4. Search adds the policy passages that explain how to get or send them. LLM 3 writes the email from these facts only.

Search never decides what is missing. Answers to other questions use the same search but follow the normal email approval rules, so they go to the handler.

**A draft on request.** On the claim page, the handler can ask the agent to draft an email to anyone on the claim, with an optional note on what it should say. The agent searches the policies with that note, or with the claim's stage when there is none, and writes the email from the claim, its brief, its open items, the person's last email and the passages it found. It is always a written email, so it waits for the handler, and the manager too when the rules say so. Asking again replaces a requested draft nobody has sent. The request is recorded on the timeline.

**Every draft shows its sources.** A draft written after a policy search shows the passages the agent used next to it, wherever a person approves it, so they can check what it relied on.

This needs two additions from other steps: the claim record stores its circumstances (step 1), and each document has a `verification` of verified, pending or rejected (step 2).

Code sets `verification`, with no LLM. A document is verified only when both checks pass:

- **Read correctly:** every required field has an extraction confidence of 0.90 or higher. The limit is a placeholder in config, to be set in the pilot by comparing scores with documents handlers have already checked.
- **Facts match:** the claim ID, VIN and dates match the claim, and all required fields and signatures are present.

Any other document stays pending and goes to the handler, who verifies or rejects it. Code never rejects a document.

### Document facts for the agent

Each document type has a strict JSON schema, built from the field list in `required_documents.yaml`. Every time a claim agent wakes, `document_context` gives it:

- **Verified documents:** their facts as typed values that match the schema, sent together with that schema. A value that can't be read is null, never a guess.
- **Other documents:** only the type, status and reason. Their values are left out, so the agent can't repeat details nobody has verified.

Step 4 runs `check_document` when a document arrives and loads `document_context` with the claim brief. A document sent as verified needs a record of who verified it.

## Tracing

Every claim agent run sends one trace to Langfuse Cloud, with the claim ID as the Langfuse session. A trace shows each LLM step, the policy passages found, tokens, cost, time and errors. If Langfuse is down, the claim still gets processed.

Each claim's dashboard page has an **Agent activity** panel with its runs, steps, passages used, cost and failures, and a link to the full trace. The API reads this from Langfuse, so its keys never reach the browser.

Langfuse holds debugging data, not the audit trail, which stays in the timeline. Traces contain email text, so a pilot with real claims needs masking plus client approval, or self-hosted Langfuse.

## Synthetic data

- 5 handlers with different habits, such as prompt, overloaded, and slow on appeals
- About 40 claims across all stages, with email threads
- One JSON file per document, shaped like the client's extraction output:

```json
{
  "document_id": "DOC-00192",
  "claim_id": "CLM-2026-00041",
  "type": "repair_estimate",
  "source_file": "estimate_00041.pdf",
  "received_at": "2026-11-18T14:05:00Z",
  "verification": "verified",
  "fields": { "total": { "value": 4820.50, "confidence": 0.97 } },
  "text": "..."
}
```

Each test email carries the expected claim, stage and next actor, so accuracy can be measured. Planted problem cases: missing claim ID, "any update?" emails on a neglected claim, conflicting documents, a claimant who never replies, an out-of-office reply, a routine-looking email that mentions a lawyer, an appeal on day 59 and one on day 61, and an email that tries to instruct the AI.

## Dashboard

- **Pipeline:** a column per stage, with claims colored by status. Click one for its timeline, brief, documents, agent activity and the reason it was flagged.
- **Handlers:** open claims, stale count and average response time.
- **Claim page:** the next step at the top, with the form to do it and any email waiting for approval.
- **Approvals:** everything waiting for the handler or manager: drafts, claim steps, stage moves, documents and emails with no claim. Each decision opens the next item.
- **Sent automatically:** every email the agents sent alone, so the manager can spot-check them.
- **Swarm:** a timeline of claim agents running side by side, with time, cost and failures. Compare 1, 5 and 25 at once.
- **Review the run:** each claim the swarm worked on, with the email received next to the proposed reply. After a decision, the next claim that needs one opens by itself.
- **Simulator:** advance the clock, inject an email, change limits, and watch each workflow step with its inputs and outputs.

The demo uses a role switcher in place of login.

## Stack and path to pilot

Python, LangGraph and FastAPI for the backend; Next.js for the dashboard. These parts sit behind interfaces so they can be swapped:

| Part | Demo | Pilot |
|---|---|---|
| Inbox | Synthetic emails | Outlook through Microsoft Graph |
| Documents | JSON files | Client's extraction system |
| Database and checkpointer | SQLite | Postgres |
| Clock | Simulated | Real time with a daily job |
| Users | Role switcher | Company sign-in with roles |

Before real data is used, the pilot also needs a privacy and retention review, encryption, access logging, and approval to send claim data to the LLM provider.

## Seven build steps

| Step | Build | Done when |
|---|---|---|
| 1. Claim rules | Stages, allowed moves, stale engine, email approval rules, simulated clock, job queue and claim lock interfaces | Tests pass for every limit, holidays, the 2-day manager alert, both appeal windows and every email approval rule |
| 2. Synthetic data | Database, 5 handlers, about 40 claims, emails, JSON documents, expected answers | One command loads a repeatable dataset that includes every planted case |
| 3. Dashboard | Pipeline, handler view, simulator clock | Manager can advance time and see claims go stale and escalate |
| 4. Claim agent | The three LLM steps, claim memory, policy search, Langfuse tracing and the Agent activity panel, one claim at a time | An injected email updates the right claim and produces a draft, "what do you still need?" lists only unverified documents, and the run appears on the claim's page |
| 5. Sending and approvals | Automatic routine emails, pause and resume, handler and manager queues, simulated send | Receipts send alone, a sensitive draft survives a restart, and a denial can't send without both approvals |
| 6. Swarm | Dispatcher, retries, concurrency cap, swarm view | 25 claims run in parallel, a paused claim doesn't block others, no claim is updated twice, and a 5,000-claim load test passes with the stand-in agent |
| 7. Evaluation and pilot plan | Accuracy, cost and speed at 1, 5 and 25 agents; Outlook, Postgres, sign-in and compliance scope | Results are reported against the expected answers, and the pilot scope is ready for the client |

Policy knowledge is a separate piece that step 4 uses. It needs an OpenAI key to embed the documents.

Steps 1 to 3 need no LLM or API key. Step 6 starts with a stand-in agent that makes no LLM calls, so parallel behavior is tested before it costs anything.

## Assumptions to confirm

1. The agent stops after 3 unanswered automatic follow-ups and gives the handler a task.
2. The manager's 2 days are business days, counted from when the handler's task is due.
3. In stage 9, the manager gets no alerts until the 60-day resolution deadline is missed, even if a task sits for 2 days.
4. Every email in stages 8, 9 and 10 needs approval, including receipts.
5. The NAIC model regulation expects a decision, or a written reason for delay, within 21 days of a completed proof of loss, then an update every 45 days. The synthetic policies promise this, but the stale engine has no such clock. It should be added in step 1.
