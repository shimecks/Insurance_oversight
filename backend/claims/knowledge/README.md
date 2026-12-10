# Policy knowledge

The policy documents the claim agent uses to answer claimants, and the code that searches them.

**These policies are synthetic.** They were written for the demo from common US industry practice. They are not legal advice and belong to no real insurer. The client must replace them with its own approved policies before the pilot, because the rules vary by state.

## How an answer is built

1. `checklist.py` compares the documents the claim requires with those received and verified. Code does this, so the list doesn't depend on search or an LLM.
2. `search.py` finds policy passages that match the claimant's question.
3. `answer.py` combines both. The claim agent (step 4) writes the email from that.

## Document check and facts

1. `schemas.py` builds a JSON schema for each document type from `required_documents.yaml`.
2. `verify.py` marks a document verified, or pending with the reasons. It never rejects one or changes a person's decision.
3. `context.py` gives the agent the facts from verified documents, with their schemas. Unverified documents appear without their values.

To change what a document must contain, edit `required_documents.yaml`. The schema, check and context all follow it.

## Approval setting

Each policy has an `approval` setting. `handler` marks sensitive topics such as coverage, amounts and appeals. The email approval rules still make the final decision about sending.

## Commands

Run from `backend/` after creating the environment described in `CLAUDE.md`. The first three need `OPENAI_API_KEY` in the project's `.env`.

```
.venv\Scripts\python -m claims.knowledge build
.venv\Scripts\python -m claims.knowledge ask "Which forms do I still need?"
.venv\Scripts\python -m claims.knowledge evaluate
.venv\Scripts\python -m pytest
```

Run `build` again after editing a policy. Searching with an outdated index gives an error.

## Sources

| Topic | Source |
|---|---|
| Reply, decision, update and payment times; denial letters; total loss, parts, towing and storage | [NAIC Model Regulation 902](https://content.naic.org/sites/default/files/model-law-902.pdf) |
| Duties after a loss: notice, police, inspection, proof of loss, records, exams | [ISO Personal Auto Policy PP 00 01, Part E](https://doi.nv.gov/uploadedfiles/doinvgov/_public-documents/Consumers/PP_00_01_06_98.pdf) |
| Proof of loss, police report, repair shops, rental after theft | [Illinois Department of Insurance](https://idoi.illinois.gov/consumers/consumerinsurance/auto/filing-an-auto-claim-with-your-own-insurance-company.html) |
| Title, odometer statement, power of attorney, loan details | [Progressive: total loss](https://www.progressive.com/claims/faq/total-loss/) |
| Theft documents, 7 to 14 day wait, recovered vehicles | [Allstate: stolen car](https://www.allstate.com/resources/car-insurance/what-to-do-if-car-is-stolen) |
| Injury application, medical bills, wage verification | [New York no-fault forms](https://www.dfs.ny.gov/apps_and_licensing/property_insurers/nofault) |

The 60-day appeal limits come from this project's plan. These details are our assumptions, not from the sources: four photos, PDF only, notarized theft affidavit, shipping all keys, and which circumstances trigger each document.

## Search quality

On December 9, 2026, the right section came first for 19 of 24 test questions and was in the top 4 for 23. The miss was "Will you pay for a loaner while mine is in the shop?". These questions were written by the same author as the policies, so retest with real claimant emails.
