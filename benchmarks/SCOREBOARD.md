# Second Source benchmark scoreboard

Every case is a full investigation against a target Second Source has never seen the source of. Scores are held-out verification results: passed/total behavioral cases, measured after the model is frozen. Indeterminate cases never count as passes, and every case is published, pass or fail.

- Generated: 2026-12-02T11:42:57.991326+00:00
- Release gates: **PASS**

| Case | Held-out score | Passed | Failed | Indeterminate | Determinate rate | Verdict | Requests | Duration (s) |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| Notes API with validation quirks | 16/16 | 16 | 0 | 0 | 1.000 | match_on_measured_cases | 47 | 0.5 |
| Paginated widgets (limit/offset) | 16/16 | 16 | 0 | 0 | 1.000 | match_on_measured_cases | 47 | 0.6 |
| Authenticated items with per-user isolation | 20/20 | 20 | 0 | 0 | 1.000 | match_on_measured_cases | 56 | 0.6 |

## Gates

All release gates passed.

Regenerate with `python -m benchmarks.run_benchmarks` from the repository root. Machine-readable results: `benchmarks/results/latest.json`.
