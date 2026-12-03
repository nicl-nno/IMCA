# Source-memory repair comparison on six additional tasks

No memory, IMCA and Codebase-Memory each passed the benchmark tests on the same four of six tasks. This block shows no repair-success advantage from memory.

## Setup

Two new SWE-bench Verified tasks were selected per repository using metadata and seed 731029. Earlier tasks were excluded. The repositories were used in development, so the separation is at task level.

Each task had one attempt per condition with GLM-5.3-Flash through OpenCode 1.3.5. Starting source, main prompt, ordinary command tool and budget rules were identical within a task. Limits were 20 forwarded requests, 900 seconds including waits and 8,192 output tokens per completion. Each condition-order permutation was used once. The 18 attempts used 229 of 360 allowed requests. Four reached the request limit; their patches remain included. No attempt was repeated.

Memory was optional. IMCA used structural retrieval with BM25 fallback, without a dense channel. Native Codebase-Memory v0.12.1 used fast mode without semantic indexing. Both received the same starting Python source files.

## Results

| Task | No memory | IMCA | Codebase-Memory |
| --- | --- | --- | --- |
| Requests 1921 | Unresolved | Unresolved | Unresolved |
| Pytest 10051 | Passed | Passed | Passed |
| Sphinx 8721 | Passed | Passed | Passed |
| Requests 1766 | Passed | Passed | Passed |
| Pytest 5809 | Passed | Passed | Passed |
| Sphinx 7462 | Unresolved | Unresolved | Unresolved |

Passed means all required and preserved benchmark tests passed. Original-source controls were unresolved on all six tasks. Evaluation used SWE-bench 4.1.0 grading, pinned images, project Python 3.9, source-path imports and a local HTTP/HTTPS fixture for Requests. Benchmark test data was accessed after all outputs were frozen.

| Condition | Model forwards | Mean active seconds | Reported total tokens | Attempts using memory |
| --- | ---: | ---: | ---: | ---: |
| No memory | 76 | 379.59 | 633,893 | 0/6 |
| IMCA | 76 | 391.92 | 957,783 | 3/6 |
| Codebase-Memory | 77 | 394.84 | 744,757 | 6/6 |

Active time includes request spacing and excludes preparation and grading. Provider-reported tokens include repeated context; all 229 requests had usage records. Six paired observations do not establish an efficiency advantage.

## Case review

On Requests 1921, all three patches fixed session headers set to `None`. The preserved test `test_pyopenssl_redirect` failed on original and patched source because its hardcoded external host was unavailable. The unresolved score was retained. Five fail-to-pass-labelled tests already passed on original source.

On Pytest 5809, both memory searches returned `create_new_paste` first. All variants changed `lexer=python3` to `lexer=text` and passed, using nine, eight and six requests respectively.

On Sphinx 7462, IMCA alone fixed the annotation-parser test with separate `(` and `)` punctuation nodes. All variants left the AST-unparser test failing. Codebase-Memory returned that unparser in its second search, but did not modify its file. IMCA made no memory calls on this task, so its partial repair cannot be attributed to retrieval.

Evidence includes prompts, exact patches, test observations, tool counts, memory results and provider usage. The script reproduces the recorded analysis; fresh model execution requires the experimental runner.
