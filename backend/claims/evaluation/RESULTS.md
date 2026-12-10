# Evaluation results

Model: `openai/gpt-6-luna`. Run on December 10, 2026. Created by `python -m claims.evaluation`.

- **Held-out emails** were never used to adjust the agent's instructions, so they are the fairer score.
- **Sample inbox** emails were used to adjust the instructions, so expect a higher score.
- Both sets are small and synthetic. One email is worth several percentage points.

## Held-out emails

| Measure | 1 agent | 5 agents | 25 agents |
|---|---|---|---|
| Right claim, or human review | 18 of 18 | 18 of 18 | 18 of 18 |
| Right stage | 16 of 16 | 16 of 16 | 16 of 16 |
| Right next actor | 16 of 16 | 16 of 16 | 16 of 16 |
| Exact sensitive topics | 14 of 16 | 15 of 16 | 13 of 16 |
| Automated email recognized | 16 of 16 | 16 of 16 | 16 of 16 |
| Emails with a missed sensitive topic | 0 | 0 | 0 |
| Sensitive emails answered without a person | 0 | 0 | 0 |
| Claims worked | 16 | 16 | 16 |
| Claims failed | 0 | 0 | 0 |
| Time | 114 s | 26 s | 12 s |
| Cost | $0.0104 | $0.0097 | $0.0100 |
| Cost for each claim | $0.00065 | $0.00061 | $0.00062 |

| Email | Measure | Expected | Actual | Runs |
|---|---|---|---|---|
| HLD-09 | Exact sensitive topics | none | coverage | 2 of 3 |
| HLD-10 | Exact sensitive topics | lawyer | coverage, lawyer | 1 of 3 |
| HLD-15 | Exact sensitive topics | none | amount | 3 of 3 |

## Sample inbox

| Measure | 1 agent | 5 agents | 25 agents |
|---|---|---|---|
| Right claim, or human review | 16 of 16 | 16 of 16 | 16 of 16 |
| Right stage | 15 of 15 | 14 of 15 | 15 of 15 |
| Right next actor | 14 of 15 | 14 of 15 | 14 of 15 |
| Exact sensitive topics | 13 of 15 | 14 of 15 | 13 of 15 |
| Automated email recognized | 15 of 15 | 15 of 15 | 15 of 15 |
| Emails with a missed sensitive topic | 0 | 0 | 0 |
| Sensitive emails answered without a person | 0 | 0 | 0 |
| Claims worked | 14 | 14 | 14 |
| Claims failed | 0 | 0 | 0 |
| Time | 121 s | 28 s | 19 s |
| Cost | $0.0118 | $0.0112 | $0.0110 |
| Cost for each claim | $0.00084 | $0.00080 | $0.00079 |

| Email | Measure | Expected | Actual | Runs |
|---|---|---|---|---|
| EML-90001 | Right stage | appeal_resolution | appeal_filing | 1 of 3 |
| EML-90008 | Exact sensitive topics | amount | amount, coverage | 2 of 3 |
| EML-90010 | Exact sensitive topics | none | amount | 3 of 3 |
| EML-90013 | Right next actor | claimant | handler | 3 of 3 |
