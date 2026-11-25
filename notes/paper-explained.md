# The paper, explained plainly

## One-sentence version

When a small model's tool call fails and the harness pastes that call back into the transcript,
the model treats it as an example to copy, not a mistake to avoid.

## The setup

An agent loop goes: model emits a tool call → harness runs it → result goes back in the
transcript → model continues. When a call fails, the standard move is to leave the call in
history and append the error ("old_str not found"). The assumption: the error is corrective.

## What they measured

**Corrective gain:** how much the failure record changes the log-probability of re-emitting the
call that just failed. If feedback helps, that probability should drop. It rose, for every
instruction-tuned model they tested (6 checkpoints, 135M–1.7B, 4 families).

From the abstract:
- Over a fixed set of 4 candidate actions (the failed call, the correct one, two plausible wrong
  ones), the normalised probability of repeating the failed call goes from **0.06 to 0.54**.
- Greedy decoding reproduces the failed call token for token on **19%** of items after the
  failure vs **0%** before.

## Why it happens

They split the effect into:
- **surface form:** the failed call is in context as a token sequence the model can copy;
- **semantics:** the fact that it was marked as failed.

About **83%** of the damage comes from the surface form. Small models are strong copiers; recent
context is the cheapest thing to copy.

## What fixes it (and what doesn't)

> Numbers below are from my reading notes, not the abstract. Re-check against the paper before
> quoting them in an interview.

- **Abstract feedback** (replace the verbatim call with a harness-written description of the
  failure): removes about 76% of the effect. This is what `fb_abstract` tests.
- **Decoder ban** (forbid re-emitting the exact failed call): exact repeats 31% → 8%, task success
  unchanged. Fewer repeats is not the same as more solved tasks.
- **"Do not repeat" instruction:** no help. You can't instruct away something in the context.
- **Clean restart** (delete the failed step entirely): worst, repeats 31% → 80%. Without any trace
  of the failure, the model just produces its most likely call again, which is the one that failed.

## How my replication differs

| | paper | mine |
|---|---|---|
| models | 135M–1.7B | Qwen2.5-Coder 3B, 7B |
| setting | single-step probe items | full multi-step coding agent, 12 tasks |
| metric | log-prob gain, greedy exact repeat | behavioural repeat rates, pass rate |
| repeats | immediate | immediate **and** within next 3 calls |

## Interview questions to be ready for

**Why behavioural and not log-probs?** Ollama's OpenAI endpoint doesn't return logprobs. Behaviour
is also what a harness engineer cares about: did the agent waste a step?

**Why "within 3 calls"?** In my old 3B traces, exact immediate repeats were 14% of failures but
repeats within 3 calls were 45%. The model reads a file and then retries the same broken edit.
Immediate-only would miss most of it.

**Why bootstrap over runs, not over failures?** Failures in one run share a task, a context and a
model state. Treating them as independent makes the CI too narrow.

**Why ignore calls in the same model turn?** They were generated before the error came back, so
they can't be a response to it. (EmailBench makes the same point about next-call rates.)

**What's the main confound?** `fb_abstract` changes more than surface text: it shortens context and
hides the wrong `old_str`, which might have helped the model fix it. A cleaner test would keep the
length fixed, e.g. replace the arguments with same-length filler.

**What would change your mind?** If abstract feedback cut repeats but pass rate dropped, the
verbatim call carries useful information, and the right fix is a description that keeps it
(e.g. "your old_str did not match; the closest line in the file is …").

**What does this mean for harness design?** Treat failure feedback as something the harness
designs, not something it forwards. Same lesson as mini-harness: deterministic controls beat
instructions.
