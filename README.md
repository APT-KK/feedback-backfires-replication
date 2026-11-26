# Replicating "Feedback That Backfires" in a coding-agent harness

**Status:** 7B experiment complete; 3B sweep in progress.

**Paper:** Gumaan, *Feedback That Backfires: Why Small Language Model Agents Repeat the Call They Just
Watched Fail* (arXiv 2608.23651).
**Implementation:** [mini-harness](https://github.com/APT-KK/mini-harness): the `failure_feedback` option
and `evals/repeat_rate.py`.

## The claim being tested
Agent harnesses usually put a failed tool call and its error back into the context, assuming the model will learn
from it. The paper finds that for small models (135M–1.7B) this makes the model *more* likely to repeat the exact
failed call, mostly because the failed call's text sits in the context. Its fix is to replace the verbatim call with a
harness-written description of the failure. A plain "do not repeat" instruction did not help.

## Why I tested it
In my own harness traces, failed edits were the top error, and my prompt-level rules didn't change behaviour, which
matches the paper's finding about instructions.

## Method
- Two configs that differ **only** in how failures are fed back:
  - `fb_verbatim`: the failed call stays in history, followed by the error (standard harness behaviour).
  - `fb_abstract`: the failed call's arguments are removed from history and replaced by a description of the failure.
- Same 12 coding tasks, hidden grading tests, verification gate on, commands and grading in a rootless container.
- Behavioural metric (token probabilities aren't exposed through Ollama's OpenAI-compatible API). For each failed
  call: is the **next** call an exact repeat (same tool, same full arguments, compared by hash), and does an exact
  repeat occur **within the next 3 calls**? Early 3B traces showed repeats in a multi-step agent are mostly delayed
  (14% immediate vs 45% within 3 calls), so I report both.

## Results: Qwen2.5-Coder-7B (8K context), 12 tasks x 3 runs = 36 runs per config

| config | failed calls | exact immediate repeat | repeat within 3 calls | same tool + file next | pass rate | false "done" |
|---|---|---|---|---|---|---|
| fb_verbatim | 49 | 14% | **41%** | 37% | 9/36 (25%) | 6 |
| fb_abstract | 63 | 2% | **8%** | 27% | 9/36 (25%) | 6 |

## Findings
- **The paper's effect replicates at 7B.** Removing the failed call's text cut repeats within 3 calls about 5x
  (41% -> 8%) and exact immediate repeats from 14% to 2%.
- **As in the paper, fewer repeats did not mean more solved tasks**: 25% pass rate in both configs.
- **The effect persists above the paper's 1.7B ceiling**, at least behaviourally.
- **The classic loop is "edit failed, send the same edit again"**: after `old_str not found`, the next call was the
  identical edit in 6 of 23 cases with verbatim feedback and 0 of 16 with abstract feedback.
- **Abstract runs made more failed calls (63 vs 49)**: the model stops repeating, but its new attempts also fail.
  The fix changes *how* it fails, not *whether* it succeeds.

## Limitations
- One model family, 36 runs per config. Failed calls cluster within runs, so per-call percentages overstate precision.
- Behavioural metric only, with no log-probability analysis.
- Hooks were off in both configs, and the agent edited visible tests in 3 runs (1 abstract, 2 verbatim). Grading uses
  hidden tests, so pass rates are unaffected.
- 3B results pending.
