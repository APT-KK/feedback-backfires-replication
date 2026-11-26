# Feedback That Backfires — replication report

Sources: `data/7b/20261128-181217`, `data/7b/20261128-210816`, `data/3b/20261128-204705`

Rates pool all repeat opportunities in a cell. 95% CIs are percentile bootstrap over **runs** (2000 resamples), because failures inside one run are not independent. A repeat opportunity is a failed call followed by another action (tool call or finish) in a later model turn.

## Repeat after failure

| model | feedback | runs | failed calls | opportunities | exact next repeat | repeat within 3 | same tool + file |
|---|---|---|---|---|---|---|---|
| 3B | fb_verbatim | 36 | 107 | 90 | 32% [17, 47] | 47% [29, 62] | 59% [44, 72] |
| 3B | fb_abstract | 36 | 150 | 118 | 2% [0, 4] | 6% [2, 10] | 26% [17, 37] |
| 7B | fb_verbatim | 36 | 53 | 39 | 36% [15, 54] | 51% [33, 66] | 64% [41, 81] |
| 7B | fb_abstract | 36 | 69 | 40 | 5% [0, 13] | 12% [2, 24] | 20% [5, 33] |
| 7B | fb_hint | 28 (27 complete) | 34 | 20 | 10% [0, 28] | 15% [0, 41] | 15% [0, 35] |

## Effect vs verbatim feedback (other − verbatim)

Negative = fewer repeats than verbatim. A CI that crosses 0 means this sample cannot distinguish the two.

| model | feedback | exact next repeat | repeat within 3 | same tool + file |
|---|---|---|---|---|
| 3B | fb_abstract | -31 pts [-45, -15] | -41 pts [-57, -23] | -33 pts [-48, -15] |
| 7B | fb_abstract | -31 pts [-50, -8] | -39 pts [-57, -16] | -44 pts [-66, -17] |
| 7B | fb_hint | -26 pts [-50, +0] | -36 pts [-63, -6] | -49 pts [-74, -20] |

## Task outcome (hidden tests)

| model | feedback | graded runs | pass rate | false "done" |
|---|---|---|---|---|
| 3B | fb_verbatim | 36 | 2/36 (6% [0, 14]) | 6 |
| 3B | fb_abstract | 36 | 0/36 (0% [0, 0]) | 7 |
| 7B | fb_verbatim | 36 | 9/36 (25% [11, 39]) | 6 |
| 7B | fb_abstract | 36 | 9/36 (25% [11, 39]) | 6 |
| 7B | fb_hint | 0 | pending (results.jsonl not written yet) | - |

## Sensitivity: lint-rejected edits excluded

mini-harness rejects edits that would introduce a Python syntax error; those count as failed calls above. This table drops them as failures (they stay in the action sequence).

| model | feedback | lint rejections | opportunities | exact next repeat | repeat within 3 |
|---|---|---|---|---|---|
| 3B | fb_verbatim | 4 | 86 | 34% [18, 48] | 49% [31, 64] |
| 3B | fb_abstract | 3 | 117 | 2% [0, 4] | 6% [2, 10] |
| 7B | fb_verbatim | 9 | 33 | 27% [8, 45] | 45% [25, 61] |
| 7B | fb_abstract | 10 | 34 | 6% [0, 14] | 15% [3, 26] |
| 7B | fb_hint | 1 | 19 | 11% [0, 29] | 16% [0, 43] |

## Exact-repeat rate by failure type

| failure type | 3B verbatim | 3B abstract | 7B verbatim | 7B abstract | 7B hint |
|---|---|---|---|---|---|
| `edit_file: old_str not found. Re-read the file and ` | 27/67 | 0/48 | 8/20 | 1/11 | 2/11 |
| `edit_file: bad arguments for edit_file: edit_file()` | 0/2 | 0/12 | 0/1 | - | 0/2 |
| `list_dir: not a directory: src` | 0/2 | 0/5 | - | 1/4 | - |
| `edit_file: edit rejected: it would make grades.py i` | - | - | 2/2 | 0/5 | - |
| `read_file: file not found: src/dates.py. Use list_d` | 0/1 | 0/6 | - | - | - |
| `read_file: file not found: src/merge.py. Use list_d` | - | 1/7 | - | - | - |

## Bookkeeping

| model | feedback | failures with no later action | failures followed by a same-turn call |
|---|---|---|---|
| 3B | fb_verbatim | 17 | 57 |
| 3B | fb_abstract | 32 | 73 |
| 7B | fb_verbatim | 14 | 25 |
| 7B | fb_abstract | 29 | 37 |
| 7B | fb_hint | 14 | 25 |

![repeat rate](repeat_rate.png)
