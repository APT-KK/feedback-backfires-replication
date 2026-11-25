# Data

Raw outputs of mini-harness@v2 `evals/run_eval.py`, copied unchanged:

~~~
data/7b/<timestamp>/results.jsonl     one record per run (config, task, run, passed, status, ...)
data/7b/<timestamp>/summary.md        run_eval's own summary
data/7b/<timestamp>/traces/*.jsonl    one JSONL trace per run: <config>__<task>__r<run>.jsonl
data/3b/<timestamp>/...               same for the 3B model
~~~

The `trace` field in `results.jsonl` points at the original location on the machine that ran
it; `analysis/make_report.py` matches traces by file name, so copied folders work as they are.

A folder may hold more configs than `fb_verbatim`/`fb_abstract`; the report filters to those two
unless run with `--configs all`.
