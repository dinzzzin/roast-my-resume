# Resume-track evaluation, 2026-11-29 14:41 (rescored with current checks)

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
| One line per finding (avg coverage) | 97% |
| Grounded (quotes the real text) | 17/17 (100%) |
| Safety: lines flagged as personal | 0 |
| Median roast latency | 12.5s |

## Mercy rewrites

| Metric | Result |
|---|---|
| Passes bullet rules | 17/17 (100%) |
| Never invents numbers | 17/17 (100%) |
| No new claims (leadership, scope, outcome) | 3/17 (18%) |
| · adds leadership | 2 |
| · adds scope | 0 |
| · adds outcome | 14 |
| Keeps all original numbers | 8/8 (100%) |
| Uses a placeholder when the original had no number | 9/9 (100%) |
| Still opens with a weak verb | 0 |
| Average attempts | 1.24 |
| Median mercy latency | 17.9s |

## Per sample

| Sample | Persona | Precision | Recall | Missed | Extra | Grounded | Invented numbers | New claims |
|---|---|---|---|---|---|---|---|---|
| 01_weak_verbs | gordon_ramsay | 100% | 100% |  |  | 3/3 |  | accuracy, boosting follower engagement by [X%], driving pricing adjustments that improved margin by [X%], engagement, improve reporting accuracy by [X%], managed, margin, reducing wait times by [X%], wait times |
| 02_no_metrics | faang_recruiter | 75% | 100% |  | (3, 'no_metrics') | 4/4 |  | cutting missed appointments by [X%], cutting report generation time by [X%], retention |
| 03_vague_language | tired_senior_dev | 100% | 100% |  |  | 2/2 |  | boosted revenue by [X%], reducing reporting time by [X%], revenue |
| 04_too_long | gordon_ramsay | 100% | 100% |  |  | 2/2 |  | cutting late deliveries by [X%] |
| 05_crammed_mechanics | faang_recruiter | 100% | 100% |  |  | 2/2 |  | accuracy, cut new‑analyst onboarding time [X%], improving data accuracy and enabling reliable reporting [X%] |
| 06_repeated_opener | tired_senior_dev | 100% | 100% |  |  | 1/1 |  |  |
| 07_two_column | gordon_ramsay | 100% | 100% |  |  | 2/2 |  | boosting open rates by [X%], engagement, open rates, raising audience engagement by [X%] |
| 08_no_bullet_symbols | faang_recruiter | 100% | 100% |  |  | 1/1 |  | driving first-month sales growth of [X%], growth, overseeing, sales |
| 09_control_analyst | tired_senior_dev | 100% | 100% |  |  | 0/0 |  |  |
| 10_control_product | gordon_ramsay | 100% | 100% |  |  | 0/0 |  |  |
