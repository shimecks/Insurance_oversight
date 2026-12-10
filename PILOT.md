# Pilot scope

What it takes to move one real team (one manager, five handlers) from the demo to live claims. `ARCHITECTURE.md` has the design. `backend/claims/evaluation/RESULTS.md` has the measured accuracy, cost and speed.

## Recommended rollout

| Phase | What the agent does | Move on when |
|---|---|---|
| 1. Shadow | Reads a copy of the mail and drafts replies. Sends nothing. | Handlers have scored at least 200 real emails, and no sensitive email would have been answered without a person |
| 2. Handlers approve everything | Automatic sending is off for the team. Every email waits for a handler. | Two weeks with no wrong claim match and no wrong stage move |
| 3. Automatic routine emails | Receipts, document reminders and follow-ups send alone. The manager spot-checks them. | The client signs off |

The 200 emails and two weeks are proposals for the client to agree.

## Work to build

### Outlook
- Read and send through Microsoft Graph, behind the existing inbox and `Mailer` interfaces.
- Needs the `Mail.Read` and `Mail.Send` application permissions and admin consent. By default these cover every mailbox in the organization, so the client's Exchange admin must limit the app to the claims mailboxes.
- Graph can notify us of new mail. A mail subscription lasts under seven days, so a job must renew it. A regular delta query catches any message a notification missed.
- The mailer must use the email's ID to avoid sending twice after a crash.
- Attachments must be passed from Outlook to the client's extraction system, and its results passed back.

### Postgres
- `ClaimStore` uses one SQLite-only function, `insert ... on conflict`, which Postgres has in its own dialect.
- Replace the SQLite checkpointer with LangGraph's Postgres one.
- Replace the in-program claim lock with a database lock for each claim, and the in-program queue with a durable one. Both already sit behind interfaces.
- Add backups and schema migrations.

### Sign-in and roles
- Company sign-in, with the handler and manager roles taken from the directory. The demo's role switcher goes away.
- **The API must check who is asking.** Today it trusts the `user_id` it is sent, and anyone who can reach it can read every claim.
- Managers see only their own team. Every claim already has a `team_id`.

### Real time
- Replace the simulated clock with the system clock and a daily job at the start of each business day.
- Remove the simulator, demo mailbox and reset routes.

### Handler actions
These are built: assigning claims, recording every finding, decision and appeal outcome, writing emails and logging notes. Still missing for real claims:
- A written reason to the claimant when a decision is delayed (see the 21-day and 45-day rule in `ARCHITECTURE.md`).
- A dollar limit above which the manager must approve, if the client wants one.
- Payment. The claim closes when the final letter is sent.
- A link to the policy system. Handlers check by hand that a policy was active.

## Compliance, before any real data

| Topic | Needed |
|---|---|
| State claim rules | The client checks every limit in `rules/config.yaml` against the states it works in |
| Privacy | A privacy review, a retention period for emails, drafts and saved runs, and a way to delete a person's data |
| LLM providers | Approval to send claim data to OpenRouter and OpenAI, covering retention, training and where data is processed. OpenRouter adds a second company between us and the model, so consider calling the provider directly. |
| Tracing | Traces contain email text. Mask it and get approval, or host Langfuse ourselves. |
| Security | Encryption in transit and at rest, keys in a secret store, access logging |
| Audit | Confirm that the timeline meets the client's record-keeping rules |

## Questions for the client

1. Which states does the team cover, and which holidays does it observe?
2. What does the extraction system return, and is there a confidence score for each field?
3. How does mail reach handlers today: one shared mailbox, or one each?
4. Who signs off on the approved templates?
5. Is the LLM choice acceptable to its security team?
