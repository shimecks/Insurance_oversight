# Dashboard

Shows the claims manager which claims have gone quiet and why. All statuses come from the stale engine through the API. Nothing here applies a business rule.

Set up the backend first, as described in `CLAUDE.md`. Then load the demo data and start the API from `backend/`:

```powershell
.venv\Scripts\python -m claims.data load
.venv\Scripts\python -m uvicorn claims.api.app:app
```

Start the dashboard from `dashboard/` and open http://localhost:3000:

```powershell
npm install
npm run dev
```

Set `API_URL` if the API isn't at `http://127.0.0.1:8000`.

`lib/types.ts` mirrors `backend/claims/api/schemas.py`. Change both together.

The role switcher is for the demo and is not access control. The pilot needs real sign-in.

## Pages

| Page | What it is for |
|---|---|
| Pipeline `/` | Every open claim by stage. Claims above the red line are past a limit or deadline |
| Approvals `/approvals` | What the person in "View as" has to decide: emails, claim steps, stage moves, documents and emails with no claim. Each decision opens the next item |
| Claim `/claims/[id]` | The next step and the form to do it, emails to approve, the facts and the timeline. Opening an event shows its email, and what the agent read and answered |
| Mailbox `/mailbox` | Write as a claimant or a new person, attach sample documents, and see what the agent understood, sent and drafted |
| Sent `/sent` | Emails that went out with no approval, and the switch that turns them off |
| Inbox, Swarm | Emails waiting for the agent, and running many agents at once |
| Review `/swarm/review` | Each email the latest run proposed, next to the one it answers. Each decision opens the next claim |
| Handlers, Limits | Workload for each handler, and the follow-up limits |

The manager sees all pages. Handlers see Pipeline, Approvals, Mailbox and Sent, with only their own claims.

The browser never calls the API. Pages read it on the server and changes go through `app/actions.ts`. While an agent is working, `components/live-refresh.tsx` refreshes the page.

Anything written as a letter uses the serif font, and everything else uses the sans serif. An email that has not been sent has a dashed edge.
