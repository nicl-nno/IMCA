# Source memory retrieval and ranking interventions

Selecting an operation that matches the question substantially improved IMCA retrieval on Starlette. The revised configuration and native Codebase-Memory BM25 had similar aggregate recall on Starlette and an independent Click replication; neither comparison establishes superiority.

## Source retrieval

Questions ask for functions declared directly in a module or methods declared directly in a named class. Reference declarations were extracted from the Python AST and mapped to SCIP definition locations. Both systems received the same source files and question text, with a five-result budget. Native results retained their original order, including unmapped slots.

Starlette contains 35 Python files and 96 questions; Click contains 16 files and 69 questions. Scopes with repeated direct declaration names were excluded: three in Starlette and seven in Click. Questions requiring more than five declarations were retained, although complete retrieval is impossible within the result budget.

| Source | Configuration | Mean task Recall@5 | Complete retrieval |
| --- | --- | ---: | ---: |
| Starlette | IMCA original file operation | 23.26% | 11/96 |
| Starlette | IMCA intent routing | 77.72% | 57/96 |
| Starlette | Codebase-Memory native BM25 | 77.03% | 58/96 |
| Click | IMCA original file operation | 10.13% | 2/69 |
| Click | IMCA intent routing | 74.11% | 39/69 |
| Click | Codebase-Memory native BM25 | 71.91% | 36/69 |

Intent routing resolves the unique class name and source path from corpus metadata, then uses `contained_by`; module questions retain `file_symbols`. It uses no reference method IDs. This change followed inspection of Starlette results. The same rule and method wrappers were frozen before Click outcomes.

For complete retrieval, Starlette has three IMCA-only questions and four native-only questions; Click has three IMCA-only and no native-only questions. On Click, IMCA retrieves every method of `CommandCollection`, `File` and `Path`, while native search misses required methods. Conversely, native search finds reference module functions in `_termui_impl.py`, `shell_completion.py` and `types.py` where IMCA finds none; these are partial rather than complete answers. Module questions remain weaker for IMCA on both sources.

The mean recall differences are +0.69 percentage points on Starlette and +2.20 on Click. Their 95% file-cluster bootstrap intervals are [-2.29, +2.86] and [-1.24, +7.11] points, respectively. Both include zero.

## Conditional ranking interventions

With the original Starlette file operation, 374 required declarations were present among candidates but outside the top five, across 85 questions. Each diagnostic receives one known missing target and selects at most one signal-weight multiplier from {0, 0.25, 0.5, 2, 4}. The local policy compares it with the original cutoff candidate; full comparison checks its position against every candidate. Other reference labels are used only for evaluation.

| Policy | Target recovered | Safe recovery | Task macro safe recovery | Score regressions |
| --- | ---: | ---: | ---: | ---: |
| Local boundary | 46/374 | 35/374 | 17.80% | 20 |
| Full candidate comparison | 82/374 | 62/374 | 28.20% | 0 |

Safe recovery requires recovering the supplied target, preserving the task score and retaining other originally retrieved reference declarations. Full comparison adds 27 safe recoveries, with none unique to the local policy. The task macro difference is +10.40 points, with a file-cluster bootstrap interval of [+6.20, +14.73]. Full comparison matches exhaustive replay over the same action grid. These are diagnostics supplied with a missing target.

## Whole question follow-up

An exploratory follow-up on the same 96 Starlette questions selects the nearest missing reference declaration as one probe and applies at most one common intervention per question. Complete retrieval increases from 11 questions to 20 with the local policy and 23 with full comparison. Four completions are unique to full comparison and one to the local policy. The completion-rate difference is +3.13 points, with a bootstrap interval of [0.00, +7.14]. This follow-up uses the original file operation, separately from the revised routing comparison.

The accompanying code verifies frozen routing and action choices, replays numerical rankings, and recomputes retrieval scores and intervals. Source snapshots: [Starlette](https://github.com/encode/starlette/tree/1a8efba9c802c0631c827ce431af9b0546e34ccd) and [Click](https://github.com/pallets/click/tree/874ca2bc1c30d93a4ac6e36a15ed685eafe89097). Software versions and hashes are recorded in the evidence protocol.
