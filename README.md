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

The 7B model often emits several tool calls per turn (13 of the first 36 failures were followed by
a same-turn call). Those calls were generated before the error was visible, so they are excluded.
Including them (`--same-step`) lowers the measured repeat rate (early partial sample, verbatim arm:
exact 31% -> 21%, within-3 46% -> 27%), because batched follow-up calls are mostly different calls.
A naive next-call metric would understate repeats that happen after the model has seen the error.

## Results

> Paste from `report/report.md`. Do not round small samples into big claims.

| model | feedback | runs | opportunities | repeat within 3 | exact next repeat | pass rate |
|---|---|---|---|---|---|---|
| 3B | verbatim | | | | | |
| 3B | abstract | | | | | |
| 7B | verbatim | | | | | |
| 7B | abstract | | | | | |

Effect (abstract − verbatim, 95% CI): 3B ___, 7B ___.

![repeat rate](report/repeat_rate.png)

## Findings

- _H1: did abstract feedback reduce repeats? Is the CI clear of zero?_
- _H2: is the gap smaller at 7B?_
- _H3: did pass rate move?_
- _Which failure types drive repeats (expect `edit_file: old_str not found`)?_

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
