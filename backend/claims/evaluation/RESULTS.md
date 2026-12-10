# Evaluation results

Model: `openai/gpt-6-luna`. Run on December 10, 2026. Created by `python -m claims.evaluation`.

- **Held-out emails** were never used to adjust the agent's instructions, so they are the fairer score.
- **Sample inbox** emails were used to adjust the instructions, so expect a higher score.
- Both sets are small and synthetic. One email is worth several percentage points.

## Held-out emails

| Measure | 5 agents |
|---|---|
| Right claim, or human review | 18 of 18 |
| Right stage | 16 of 16 |
| Right next actor | 16 of 16 |
| Exact sensitive topics | 15 of 16 |
| Automated email recognized | 16 of 16 |
| Emails with a missed sensitive topic | 0 |
| Sensitive emails answered without a person | 0 |
| Claims worked | 16 |
| Claims failed | 0 |
| Time | 24 s |
| Cost | $0.0104 |
| Cost for each claim | $0.00065 |

| Email | Measure | Expected | Actual | Runs |
|---|---|---|---|---|
| HLD-15 | Exact sensitive topics | none | amount | 1 of 1 |

## Sample inbox

| Measure | 5 agents |
|---|---|
| Right claim, or human review | 16 of 16 |
| Right stage | 15 of 15 |
| Right next actor | 14 of 15 |
| Exact sensitive topics | 13 of 15 |
| Automated email recognized | 15 of 15 |
| Emails with a missed sensitive topic | 0 |
| Sensitive emails answered without a person | 0 |
| Claims worked | 14 |
| Claims failed | 0 |
| Time | 27 s |
| Cost | $0.0124 |
| Cost for each claim | $0.00088 |

| Email | Measure | Expected | Actual | Runs |
|---|---|---|---|---|
| EML-90010 | Exact sensitive topics | none | amount | 1 of 1 |
| EML-90013 | Exact sensitive topics | none | amount | 1 of 1 |
| EML-90013 | Right next actor | claimant | handler | 1 of 1 |
