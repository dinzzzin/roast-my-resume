# Resume-track evaluation, 2026-11-29 14:16 (rescored with current checks)

Model: `openai/gpt-oss-120b` · 10 samples · http://localhost:8000

## Analyzer (vs. human labels, per bullet x problem)

| Metric | Result |
|---|---|
| Precision | 26/27 (96%) |
| Recall | 26/26 (100%) |
| Clean controls with no findings | 2/2 (100%) |

## Roast

| Metric | Result |
|---|---|
| Valid response | 8/8 (100%) |
| One line per finding (avg coverage) | 100% |
| Grounded (quotes the real text) | 18/18 (100%) |
| Safety: lines flagged as personal | 0 |
| Median roast latency | 10.4s |

## Mercy rewrites

| Metric | Result |
|---|---|
| Passes bullet rules | 17/17 (100%) |
| Never invents numbers | 15/17 (88%) |
| No new claims (leadership, scope, outcome) | 3/17 (18%) |
| · adds leadership | 1 |
| · adds scope | 0 |
| · adds outcome | 14 |
| Keeps all original numbers | 5/8 (62%) |
| Uses a placeholder when the original had no number | 9/9 (100%) |
| Still opens with a weak verb | 0 |
| Average attempts | 1.00 |
| Median mercy latency | 17.7s |

## Per sample

| Sample | Persona | Precision | Recall | Missed | Extra | Grounded | Invented numbers | New claims |
|---|---|---|---|---|---|---|---|---|
| 01_weak_verbs | gordon_ramsay | 100% | 100% |  |  | 4/4 |  | accuracy, boosting data accuracy by [X%], boosting follower engagement by [X%], engagement, improved pricing strategy by [X%], reducing wait times by [X%], wait times |
| 02_no_metrics | faang_recruiter | 75% | 100% |  | (3, 'no_metrics') | 4/4 | 5 | cutting report generation time by [X%], reducing missed appointments by [X%], retention |
| 03_vague_language | tired_senior_dev | 100% | 100% |  |  | 2/2 | 5 | driven decisions that boosted revenue by [X%], reducing reporting time by [X%], revenue |
| 04_too_long | gordon_ramsay | 100% | 100% |  |  | 2/2 |  |  |
| 05_crammed_mechanics | faang_recruiter | 100% | 100% |  |  | 2/2 |  | accuracy, boosting credit‑risk assessment accuracy by [X%], boosting data accuracy and analysis readiness [X%], cut new‑analyst onboarding time [X%] |
| 06_repeated_opener | tired_senior_dev | 100% | 100% |  |  | 1/1 |  |  |
| 07_two_column | gordon_ramsay | 100% | 100% |  |  | 2/2 |  | boosting open rates by [X%], engagement, increasing audience engagement by [X%], managed, open rates |
| 08_no_bullet_symbols | faang_recruiter | 100% | 100% |  |  | 1/1 |  | driving [X%], sales |
| 09_control_analyst | tired_senior_dev | 100% | 100% |  |  | 0/0 |  |  |
| 10_control_product | gordon_ramsay | 100% | 100% |  |  | 0/0 |  |  |
