# Feedback That Backfires — replication report

Sources: `data/7b/20261128-181217`

Rates pool all repeat opportunities in a cell. 95% CIs are percentile bootstrap over **runs** (2000 resamples), because failures inside one run are not independent. A repeat opportunity is a failed call followed by another action (tool call or finish) in a later model turn.

## Repeat after failure

| model | feedback | runs | failed calls | opportunities | exact next repeat | repeat within 3 | same tool + file |
|---|---|---|---|---|---|---|---|
| 7B | fb_verbatim | 36 | 53 | 39 | 36% [15, 54] | 51% [33, 66] | 64% [41, 81] |
| 7B | fb_abstract | 36 | 69 | 40 | 5% [0, 13] | 12% [2, 24] | 20% [5, 33] |

## Effect of abstract feedback (abstract − verbatim)

Negative = fewer repeats with abstract feedback. A CI that crosses 0 means this sample cannot distinguish the two.

| model | exact next repeat | repeat within 3 | same tool + file |
|---|---|---|---|
| 7B | -31 pts [-50, -8] | -39 pts [-57, -16] | -44 pts [-66, -17] |

## Task outcome (hidden tests)

| model | feedback | graded runs | pass rate | false "done" |
|---|---|---|---|---|
| 7B | fb_verbatim | 36 | 9/36 (25% [11, 39]) | 6 |
| 7B | fb_abstract | 36 | 9/36 (25% [11, 39]) | 6 |

## Sensitivity: lint-rejected edits excluded

mini-harness rejects edits that would introduce a Python syntax error; those count as failed calls above. This table drops them as failures (they stay in the action sequence).

| model | feedback | lint rejections | opportunities | exact next repeat | repeat within 3 |
|---|---|---|---|---|---|
| 7B | fb_verbatim | 9 | 33 | 27% [8, 45] | 45% [25, 61] |
| 7B | fb_abstract | 10 | 34 | 6% [0, 14] | 15% [3, 26] |

## Exact-repeat rate by failure type

| failure type | 7B verbatim | 7B abstract |
|---|---|---|
| `edit_file: old_str not found. Re-read the file and ` | 8/20 | 1/11 |
| `edit_file: edit rejected: it would make grades.py i` | 2/2 | 0/5 |
| `list_dir: not a directory: src` | - | 1/4 |
| `read_file: file not found: server.py. Use list_dir ` | 0/1 | 0/3 |
| `edit_file: old_str matches 226 times; include more ` | 1/4 | - |
| `edit_file: edit rejected: it would make report.py i` | 3/3 | - |

## Bookkeeping

| model | feedback | failures with no later action | failures followed by a same-turn call |
|---|---|---|---|
| 7B | fb_verbatim | 14 | 25 |
| 7B | fb_abstract | 29 | 37 |

![repeat rate](repeat_rate.png)
