# Replicating "Feedback That Backfires" in a real coding agent

**Paper:** Esmail Gumaan, *Feedback That Backfires: Why Small Language Model Agents Repeat the Call
They Just Watched Fail*, arXiv [2608.23651](https://arxiv.org/abs/2608.23651)
(authors' code: [Esmail-ibraheem/feedback-that-backfires](https://github.com/Esmail-ibraheem/feedback-that-backfires)).

**Harness:** [mini-harness](https://github.com/APT-KK/mini-harness) at tag `v2`, my from-scratch
coding-agent harness. This repo holds no harness code; it pins `mini-harness@v2`.

> **Status:** experiment scaffolding and analysis are done and tested. Results tables below are
> filled from `report/report.md` once the runs finish. Samples are small; read the CIs.

## The paper's claim

Agent harnesses put a failed tool call and its error back in the transcript and assume the model
learns from it. The paper measures whether that record actually helps. For small instruction-tuned
models (135M–1.7B, 6 checkpoints, 4 families) it makes things worse: after the failure record, the
model is *more* likely to emit the exact call that just failed. Most of the effect comes from the
failed call's text sitting in context (something to copy), not from the model misreading the
error. Replacing the verbatim failed call with a harness-written description of the failure removes
most of the effect. A "do not repeat" instruction does not help.

## Question

Does this hold in a **real multi-step coding agent** on **larger models (3B, 7B)**, measured by
**behaviour** rather than log-probabilities? The paper stopped at 1.7B and called extrapolating
its size trend unreliable.

## Hypotheses

- **H1:** with verbatim failure feedback, the agent repeats failed calls more often than with
  abstract feedback (paper's direction).
- **H2:** the gap is smaller at 7B than at 3B (paper's size trend).
- **H3:** pass rate on hidden tests does not change much between the two (the paper's decoder ban
  cut repeats without changing task success).

## Method

Two harness configs that differ **only** in `failure_feedback`:

| config | failed call in history | tool result the model sees |
|---|---|---|
| `fb_verbatim` | full original arguments | the raw error |
| `fb_abstract` | arguments removed | a harness-written description of what failed |

Both: verification gate on (so runs are long enough to produce repeat chances), safety hooks off,
plain-English rules off, container sandbox, 8K context (`num_ctx 8192`; at Ollama's default 4096
the system prompt and tool definitions were being truncated mid-run).

- Models: Qwen2.5-Coder 3B and 7B via Ollama (Vulkan on an RTX 4050 Laptop, 6 GB).
- Tasks: the 12 mini-harness eval tasks (visible tests for the agent, hidden tests for grading).
- 3 runs per task per config → 36 runs per cell.

### Metrics

Ollama's OpenAI endpoint gives no token log-probabilities, so this is a **behavioural**
replication. For every failed tool call (tool error, blocked call, invalid JSON, or lint-rejected
edit) that the agent follows with another action:

- **repeat within next 3 calls** (headline): an identical call (same tool, same full-argument hash)
  among the next 3 actions. In a multi-step agent, repeats are often *delayed*: the model reads a
  file, then retries the same broken edit.
- **exact next-call repeat**: the very next action is identical (closest to the paper's greedy
  exact-repeat measure).
- **same tool + same file**: looser, catches near-repeats with slightly changed arguments.
- **pass rate** on hidden tests, and false "done" claims.

Details that matter for honesty:

- Only actions from a **later model turn** count. If the model emits several calls in one turn,
  the ones after the failure were generated before the error was visible.
- A **finish attempt** counts as an action (a non-repeat), so "failed, then tried to finish" stays
  in the denominator.
- **CIs** are 95% percentile bootstrap resampling whole **runs**, because failures inside one run
  are not independent. The abstract − verbatim difference gets its own bootstrap CI.
- **Lint-rejected edits** count as failures; a sensitivity table drops them.

The 7B model often emits several tool calls per turn: 25 of 53 verbatim failures and 37 of 69
abstract failures were followed by another call in the same turn. Those calls were generated
before the error was visible, so they are excluded. Including them (`--same-step`) lowers the
measured repeat rates (verbatim: exact 36% -> 14%, within 3 51% -> 33%), because batched
follow-up calls are mostly different calls. A naive next-call metric would understate repeats
that happen after the model has seen the error. The abstract-vs-verbatim gap survives either way.

## Results

7B only so far (Qwen2.5-Coder 7B, 8K context, container sandbox, 12 tasks x 3 runs per config,
one sweep). 95% CIs are bootstrap over runs. Full tables: [`report/report.md`](report/report.md).

| model | feedback | runs | failed calls | opportunities | repeat within 3 | exact next repeat | pass rate |
|---|---|---|---|---|---|---|---|
| 7B | verbatim | 36 | 53 | 39 | 51% [33, 66] | 36% [15, 54] | 9/36 (25%) |
| 7B | abstract | 36 | 69 | 40 | 12% [2, 24] | 5% [0, 13] | 9/36 (25%) |
| 3B | verbatim | | | | | | |
| 3B | abstract | | | | | | |

Effect at 7B (abstract - verbatim, 95% CI): repeat within 3 **-39 pts [-57, -16]**, exact next
repeat **-31 pts [-50, -8]**, same tool + file -44 pts [-66, -17].

![repeat rate](report/repeat_rate.png)

## Findings

- **H1 holds at 7B.** Replacing the verbatim failed call with a harness-written description cut
  repeats sharply, and every effect CI excludes zero. Dropping lint-rejected edits does not change
  this (repeat within 3: 45% -> 15%).
- **Robust to the metric definition.** Counting calls from the same model turn as the failure
  (`--same-step`) lowers both arms but keeps the gap: repeat within 3 is 33% verbatim vs 8% abstract.
- **The effect is concentrated in `edit_file: old_str not found`**: exact repeats 8/20 with
  verbatim feedback vs 1/11 with abstract. This was also the top error in mini-harness.
- **H3 holds: fewer repeats, same task success.** Pass rate 9/36 in both arms, 6 false "done"
  claims in both. This matches the paper's decoder-ban result. The pass-rate CI is about +/-14 pts,
  so this rules out only large changes.
- **Abstract feedback changes how the agent fails, not whether it fails.** Failed calls rose from
  53 to 69. The model stops copying the failed call but makes other failing calls instead. One
  reading: the abstract description also hides the wrong `old_str`, which the model could have
  used to correct itself (see Limitations).
- **The effect is large at 7B**, above the 1.7B ceiling the paper tested. One model and one sweep
  cannot establish a size trend; H2 waits on the 3B run.
- The 7B verbatim exact-repeat rate (36%) is close to the paper's 31% baseline, but the setups and
  metrics differ, so this is not a like-for-like match.

## Link to mini-harness results

In mini-harness, plain-English rules ("re-read the file before retrying an edit") did not reduce
errors on the 3B model, while deterministic controls (verification gate, argument-alias
normalisation) did. The paper's finding that a "do not repeat" instruction fails is the same
pattern: change what is in the context, don't ask the model to ignore it.

## Limitations

- 12 small tasks, 3 runs each, one model family, quantised local models.
- Behavioural metric only; no log-probabilities, so no direct check of the paper's
  surface-form vs semantic decomposition.
- `fb_abstract` also shortens the context and hides the wrong `old_str`, which is information the
  model could have used. The two configs differ in more than "surface text present or not".
- Sampling noise: Ollama default sampling, no fixed seed.
- Repeat opportunities are not balanced: a config that fails more produces more opportunities.

## Reproduce

~~~bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
./run_experiment.sh 7b
./run_experiment.sh 3b
python analysis/make_report.py data/7b data/3b --out report
pytest -q tests
~~~

## Related work

- Gumaan, *Feedback That Backfires in Games* (arXiv 2610.30205): same effect for game moves; along
  the OLMo 2 training ladder the inversion is already in the base model and the DPO stage removes
  most of it. One reason larger, more heavily tuned models may show less of it.
- *The Parser Is Part of the Agent: Auditing Silent Tool-Call Repair in Small Language Models*
  (NeurIPS 2026): relevant to mini-harness's `recover_tool_calls` layer, which rewrites tool calls
  printed as text into real calls before they enter the history.

See [`notes/paper-explained.md`](notes/paper-explained.md) for a plain-language walkthrough.
