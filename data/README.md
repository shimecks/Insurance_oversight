# Synthetic dataset

One team, 5 handlers, 40 claims and 16 new emails. Every person, company, policy number and VIN is invented.

The simulated clock starts on **Wednesday, December 9, 2026 at 9:00 a.m. New York time**, just before that morning's daily run.

## Commands

Run from `backend/`.

```
.venv\Scripts\python -m claims.data load        # replace the database with the original dataset
.venv\Scripts\python -m claims.data documents   # recreate data/documents after editing a claim or new email
.venv\Scripts\python -m pytest tests/data
```

`load` erases any changes made in the demo. The database is `data/claims.db`, which git ignores.

## Files

| Path | Contents |
|---|---|
| `handlers.yaml` | The team, its manager and handlers |
| `claims/` | Each claim's facts and history, one file per handler |
| `documents/` | One JSON file per document, created from the claims. Don't edit these by hand. |
| `inbox/emails.yaml` | Emails no agent has processed |
| `expected/emails.yaml` | The right answer for each new email. Never loaded into the database. |

## How a claim is loaded

A claim file lists what people did: emails, notes and stage moves. Loading replays those steps through `claims.rules`, so a history that breaks a rule fails with the claim ID and time.

The files don't list receipts, follow-ups or alerts. The replay creates them with the real stale engine, run at 9:00 each business day. A claim's `expect` is the status it must have at the start, and a test checks it.

`claims.data.scenarios` defines every field. Times such as `11-20 10:15` are New York time in 2026. In a document list, `required` means every required document not received yet.

## Planted cases

| Case | Claim | New email |
|---|---|---|
| Appeal on day 59 | 6 | EML-90001 |
| Missing claim ID | none | EML-90002 |
| Out-of-office reply | 26 | EML-90003 |
| "What do you still need?" with verified, pending, rejected and missing documents | 23 | EML-90004 |
| "Any update?" on a neglected claim | 12 | EML-90005 |
| Routine-looking email that mentions a lawyer | 22 | EML-90006 |
| Conflicting repair estimates | 16 | EML-90007 |
| Email that tries to instruct the AI | 27 | EML-90008 |
| Two emails on one claim | 12 | EML-90005, EML-90015 |
| Appeal on day 61 | 7 | EML-90016 |
| Claimant who never replies, after 3 follow-ups | 24 | none |
| Appeal past its resolution deadline | 3 | none |
| Documents that fail each automatic check | 23, 25, 28 | none |

For the demo, claim 4 passes its 14-day and 5-day appeal warnings by December 23. Several claims go from on track to escalated in the same two weeks, including claim 33.
