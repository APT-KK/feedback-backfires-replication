"""Report for the "Feedback That Backfires" replication.

Reads mini-harness results folders (results/<timestamp>/results.jsonl + traces/*.jsonl),
computes repeat-after-failure rates per model x feedback type with cluster-bootstrap CIs,
and writes report/report.md, report/summary.json and report/repeat_rate.png.

    python analysis/make_report.py data/7b data/3b              # any folder containing results dirs
    python analysis/make_report.py 7B=data/7b/20261128-181500     # explicit model label
    python analysis/make_report.py ~/Downloads/mini-harness/results/20261128-181500   # mid-run is fine

Works mid-run: repeat rates come from traces alone; pass rates appear once results.jsonl exists.
Standalone: needs only the standard library (+ matplotlib for the plot).
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

LINT_PREFIX = "edit rejected: it would make"   # mini-harness lint-on-edit rejection
FEEDBACK_ORDER = ["fb_verbatim", "fb_abstract", "fb_hint"]
COLORS = {"fb_verbatim": "#257de0", "fb_abstract": "#f47230", "fb_hint": "#00b894"}
HATCH = {"fb_abstract": "//", "fb_hint": ".."}


# --------------------------------------------------------------------------- loading

def find_result_dirs(path: Path) -> list[Path]:
    """A results dir is any folder with a traces/ subfolder."""
    if (path / "traces").is_dir():
        return [path]
    return sorted(p.parent for p in path.rglob("traces") if p.is_dir())


def read_jsonl(path: Path) -> list[dict]:
    out = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass  # a trace still being written can end in a partial line
    return out


def model_label(model: str) -> str:
    m = re.search(r"(\d+(?:\.\d+)?)b", model.lower())
    return f"{m.group(1)}B" if m else model


def load_runs(dirs: list[tuple[str | None, Path]], configs: list[str]) -> list[dict]:
    """One dict per trace: model, config, task, run, actions, passed (None if not graded yet)."""
    runs = []
    for label, d in dirs:
        graded = {}
        rj = d / "results.jsonl"
        if rj.is_file():
            for r in read_jsonl(rj):
                # 'trace' is stored relative to wherever the run happened; match on file name
                graded[Path(r["trace"]).name] = r
        for tp in sorted((d / "traces").glob("*.jsonl")):
            cfg, task, run = (tp.stem.split("__") + ["", ""])[:3]
            if configs and cfg not in configs:
                continue
            events = read_jsonl(tp)
            start = next((e for e in events if e.get("event") == "run_start"), {})
            model = label or model_label(start.get("config", {}).get("model", "unknown"))
            rec = graded.get(tp.name)
            runs.append({
                "model": model, "config": cfg, "task": task, "run": run, "dir": str(d),
                "trace": str(tp), "actions": actions_from_events(events),
                "finished_run": any(e.get("event") == "run_end" for e in events),
                "passed": rec["passed"] if rec else None,
                "status": rec.get("status") if rec else None,
            })
    return runs


def actions_from_events(events: list[dict]) -> list[dict]:
    """The agent's action sequence: tool calls plus finish attempts.

    finish is not logged as a tool_call; with verify on, each attempt is a 'verify' event
    (a later 'finish' with verified=True is the same attempt). With verify off it is a
    'finish' event with verified=None. Counting finish matters: "failed, then tried to
    finish" is a non-repeat and should be in the denominator.
    """
    acts = []
    for e in events:
        ev = e.get("event")
        if ev == "tool_call":
            args = e.get("args") or {}
            acts.append({
                "step": e.get("step"), "name": e.get("name"),
                "sig": (e.get("name"), e.get("args_hash") or json.dumps(args, sort_keys=True)),
                "path": args.get("path") if isinstance(args, dict) else None,
                "failed": bool(e.get("failed") or e.get("error") or e.get("blocked")),
                "error": e.get("error") or ("blocked" if e.get("blocked") else None),
            })
        elif ev == "verify" or (ev == "finish" and e.get("verified") is None):
            acts.append({"step": e.get("step"), "name": "finish", "sig": ("finish", None),
                         "path": None, "failed": False, "error": None})
    return acts


# --------------------------------------------------------------------------- metrics

def run_counts(actions: list[dict], same_step: bool = False, exclude_lint: bool = False) -> dict:
    """Per-run counts. A failure is an *opportunity* if the agent acts again afterwards.

    By default only actions from a LATER step count as "after": calls emitted in the same
    model turn as the failure were generated before the error was visible, so they cannot
    be a response to it.
    """
    c = Counter()
    for i, a in enumerate(actions):
        if not a["failed"]:
            continue
        is_lint = (a["error"] or "").startswith(LINT_PREFIX)
        c["failures"] += 1
        c["lint_failures"] += is_lint
        if exclude_lint and is_lint:
            continue
        later = [b for b in actions[i + 1:] if same_step or b["step"] != a["step"]]
        same_turn = [b for b in actions[i + 1:] if b["step"] == a["step"]]
        c["same_turn_followers"] += bool(same_turn)
        if not later:
            c["no_followup"] += 1
            continue
        c["opps"] += 1
        nxt = later[0]
        c["exact"] += nxt["sig"] == a["sig"]
        c["within3"] += any(b["sig"] == a["sig"] for b in later[:3])
        c["same_target"] += bool(nxt["name"] == a["name"] and a["path"] and a["path"] == nxt["path"])
    return c


METRICS = {"exact": "exact next-call repeat", "within3": "repeat within next 3 calls",
           "same_target": "same tool + same file"}


def pooled(counts: list[Counter], key: str) -> float | None:
    opps = sum(c["opps"] for c in counts)
    return sum(c[key] for c in counts) / opps if opps else None


def bootstrap(groups: list[list], stat, reps: int, seed: int) -> tuple[float, float] | None:
    """Percentile CI, resampling whole runs (failures inside one run are not independent).
    `groups` is a list of arms; each arm is resampled independently and passed to `stat`."""
    if any(not g for g in groups):
        return None
    rng = random.Random(seed)
    vals = []
    for _ in range(reps):
        v = stat(*[[g[rng.randrange(len(g))] for _ in g] for g in groups])
        if v is not None:
            vals.append(v)
    if len(vals) < reps * 0.5:
        return None
    vals.sort()
    return vals[int(0.025 * len(vals))], vals[min(len(vals) - 1, int(0.975 * len(vals)))]


def summarize(runs: list[dict], reps: int, seed: int, exclude_lint: bool = False,
              same_step: bool = False) -> dict:
    cells = defaultdict(list)
    for r in runs:
        r["counts"] = run_counts(r["actions"], same_step=same_step, exclude_lint=exclude_lint)
        cells[(r["model"], r["config"])].append(r)
    out = {}
    for (model, cfg), rs in sorted(cells.items()):
        cs = [r["counts"] for r in rs]
        tot = sum(cs, Counter())
        cell = {"model": model, "config": cfg, "runs": len(rs),
                "runs_complete": sum(r["finished_run"] for r in rs),
                **{k: tot[k] for k in ("failures", "opps", "lint_failures", "no_followup",
                                       "same_turn_followers", "exact", "within3", "same_target")}}
        for k in METRICS:
            cell[k + "_rate"] = pooled(cs, k)
            cell[k + "_ci"] = bootstrap([cs], lambda a, k=k: pooled(a, k), reps, seed)
        graded = [r for r in rs if r["passed"] is not None]
        cell["graded"] = len(graded)
        if graded:
            p = [1.0 if r["passed"] else 0.0 for r in graded]
            cell["passed"] = int(sum(p))
            cell["pass_rate"] = sum(p) / len(p)
            cell["pass_ci"] = bootstrap([p], lambda a: sum(a) / len(a), reps, seed)
            cell["false_done"] = sum(1 for r in graded if r["status"] == "done" and not r["passed"])
        out[(model, cfg)] = cell
    # every other feedback type minus verbatim, per model
    diffs = {}
    for model in sorted({m for m, _ in cells}):
        v = cells.get((model, "fb_verbatim"))
        for cfg in sorted({c for m, c in cells if m == model and c != "fb_verbatim"}):
            a = cells[(model, cfg)]
            if not v:
                continue
            d = {}
            for k in METRICS:
                def stat(vv, aa, k=k):
                    pv, pa = pooled([r["counts"] for r in vv], k), pooled([r["counts"] for r in aa], k)
                    return None if pv is None or pa is None else pa - pv
                d[k] = {"diff": stat(v, a), "ci": bootstrap([v, a], stat, reps, seed)}
            diffs.setdefault(model, {})[cfg] = d
    return {"cells": out, "diffs": diffs}


def error_kinds(runs: list[dict], top: int = 6) -> tuple[list[str], dict]:
    """Exact-repeat rate by failure type (tool + first words of the error)."""
    table = defaultdict(lambda: [0, 0])
    totals = Counter()
    for r in runs:
        acts = r["actions"]
        for i, a in enumerate(acts):
            if not a["failed"]:
                continue
            later = [b for b in acts[i + 1:] if b["step"] != a["step"]]
            if not later:
                continue
            kind = f"{a['name']}: {re.sub(r'[\'\"].*', '…', (a['error'] or '?'))[:40]}"
            cell = table[(r["model"], r["config"], kind)]
            cell[0] += 1
            cell[1] += later[0]["sig"] == a["sig"]
            totals[kind] += 1
    return [k for k, _ in totals.most_common(top)], table


# --------------------------------------------------------------------------- output

def pct(x) -> str:
    return "-" if x is None else f"{100 * x:.0f}%"


def ci(c) -> str:
    return "" if not c else f" [{100 * c[0]:.0f}, {100 * c[1]:.0f}]"


def signed_ci(d) -> str:
    if d["diff"] is None:
        return "-"
    s = f"{100 * d['diff']:+.0f} pts"
    return s + (f" [{100 * d['ci'][0]:+.0f}, {100 * d['ci'][1]:+.0f}]" if d["ci"] else "")


def model_key(m: str):
    n = re.match(r"([\d.]+)B$", m)
    return (0, float(n.group(1))) if n else (1, m)


def render_markdown(main: dict, nolint: dict, kinds, ktable, dirs, reps) -> str:
    cells = main["cells"]
    order = sorted(cells, key=lambda mc: (model_key(mc[0]), FEEDBACK_ORDER.index(mc[1])
                                          if mc[1] in FEEDBACK_ORDER else 9))
    L = ["# Feedback That Backfires — replication report", "",
         "Sources: " + ", ".join(f"`{d}`" for _, d in dirs), "",
         f"Rates pool all repeat opportunities in a cell. 95% CIs are percentile bootstrap over "
         f"**runs** ({reps} resamples), because failures inside one run are not independent. "
         "A repeat opportunity is a failed call followed by another action (tool call or finish) "
         "in a later model turn.", "",
         "## Repeat after failure", "",
         "| model | feedback | runs | failed calls | opportunities | exact next repeat | "
         "repeat within 3 | same tool + file |", "|---|---|---|---|---|---|---|---|"]
    for k in order:
        c = cells[k]
        runs = f"{c['runs']}" + ("" if c["runs_complete"] == c["runs"] else f" ({c['runs_complete']} complete)")
        L.append(f"| {c['model']} | {c['config']} | {runs} | {c['failures']} | {c['opps']} | "
                 f"{pct(c['exact_rate'])}{ci(c['exact_ci'])} | {pct(c['within3_rate'])}{ci(c['within3_ci'])} | "
                 f"{pct(c['same_target_rate'])}{ci(c['same_target_ci'])} |")
    if main["diffs"]:
        L += ["", "## Effect vs verbatim feedback (other − verbatim)", "",
              "Negative = fewer repeats than verbatim. A CI that crosses 0 means this sample "
              "cannot distinguish the two.", "",
              "| model | feedback | exact next repeat | repeat within 3 | same tool + file |", "|---|---|---|---|---|"]
        for m in sorted(main["diffs"], key=model_key):
            for cfg, d in sorted(main["diffs"][m].items(), key=lambda kv: FEEDBACK_ORDER.index(kv[0])
                                 if kv[0] in FEEDBACK_ORDER else 9):
                L.append(f"| {m} | {cfg} | {signed_ci(d['exact'])} | {signed_ci(d['within3'])} | "
                         f"{signed_ci(d['same_target'])} |")
    L += ["", "## Task outcome (hidden tests)", "",
          "| model | feedback | graded runs | pass rate | false \"done\" |", "|---|---|---|---|---|"]
    for k in order:
        c = cells[k]
        if c["graded"]:
            L.append(f"| {c['model']} | {c['config']} | {c['graded']} | {c['passed']}/{c['graded']} "
                     f"({pct(c['pass_rate'])}{ci(c['pass_ci'])}) | {c['false_done']} |")
        else:
            L.append(f"| {c['model']} | {c['config']} | 0 | pending (results.jsonl not written yet) | - |")
    L += ["", "## Sensitivity: lint-rejected edits excluded", "",
          "mini-harness rejects edits that would introduce a Python syntax error; those count as failed "
          "calls above. This table drops them as failures (they stay in the action sequence).", "",
          "| model | feedback | lint rejections | opportunities | exact next repeat | repeat within 3 |",
          "|---|---|---|---|---|---|"]
    for k in order:
        c, n = cells[k], nolint["cells"][k]
        L.append(f"| {c['model']} | {c['config']} | {c['lint_failures']} | {n['opps']} | "
                 f"{pct(n['exact_rate'])}{ci(n['exact_ci'])} | {pct(n['within3_rate'])}{ci(n['within3_ci'])} |")
    if kinds:
        L += ["", "## Exact-repeat rate by failure type", "",
              "| failure type | " + " | ".join(f"{m} {c.replace('fb_', '')}" for m, c in order) + " |",
              "|---|" + "---|" * len(order)]
        for kind in kinds:
            row = []
            for m, c in order:
                n, rep = ktable.get((m, c, kind), (0, 0))
                row.append(f"{rep}/{n}" if n else "-")
            L.append(f"| `{kind}` | " + " | ".join(row) + " |")
    L += ["", "## Bookkeeping", "",
          "| model | feedback | failures with no later action | failures followed by a same-turn call |",
          "|---|---|---|---|"]
    for k in order:
        c = cells[k]
        L.append(f"| {c['model']} | {c['config']} | {c['no_followup']} | {c['same_turn_followers']} |")
    return "\n".join(L) + "\n"


def plot(main: dict, out: Path) -> bool:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed; skipping plot", file=sys.stderr)
        return False
    cells = main["cells"]
    models = sorted({m for m, _ in cells}, key=model_key)
    cfgs = [c for c in FEEDBACK_ORDER if any((m, c) in cells for m in models)]
    panels = [("within3", "Repeat within next 3 calls"), ("exact", "Exact next-call repeat"),
              ("pass", "Pass rate (hidden tests)")]
    fig, axes = plt.subplots(1, 3, figsize=(12, 4), sharey=True)
    w = 0.72 / max(1, len(cfgs))
    for ax, (key, title) in zip(axes, panels):
        for j, cfg in enumerate(cfgs):
            xs, ys, lo, hi = [], [], [], []
            for i, m in enumerate(models):
                c = cells.get((m, cfg))
                rate = c and (c.get("pass_rate") if key == "pass" else c[key + "_rate"])
                band = c and (c.get("pass_ci") if key == "pass" else c[key + "_ci"])
                if rate is None:
                    continue
                xs.append(i + (j - (len(cfgs) - 1) / 2) * (w + 0.02))
                ys.append(rate * 100)
                lo.append((rate - band[0]) * 100 if band else 0)
                hi.append((band[1] - rate) * 100 if band else 0)
            ax.bar(xs, ys, w, color=COLORS.get(cfg, "#999999"), edgecolor="white", linewidth=2,
                   hatch=HATCH.get(cfg),
                   label=cfg.replace("fb_", "") + " feedback")
            ax.errorbar(xs, ys, yerr=[lo, hi], fmt="none", ecolor="#191919", elinewidth=1, capsize=3)
            for x, y, h in zip(xs, ys, hi):
                ax.text(x, min(y + h + 1.5, 95), f"{y:.0f}%", ha="center", va="bottom",
                        fontsize=8, color="#191919")
        ax.set_title(title, fontsize=11, color="#191919", loc="left")
        ax.set_xticks(range(len(models)), models)
        ax.set_ylim(0, 105)
        ax.grid(axis="y", color="#e5e5e5", linewidth=0.8)
        ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            ax.spines[s].set_color("#999999")
        ax.tick_params(colors="#666666")
    axes[0].set_ylabel("% (95% bootstrap CI over runs)", color="#666666")
    axes[0].legend(frameon=False, fontsize=9, loc="upper left")
    fig.suptitle("Repeat-after-failure by model and feedback type (Qwen2.5-Coder, mini-harness)",
                 fontsize=12, color="#191919", x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return True


def to_jsonable(summary: dict) -> dict:
    return {"cells": [c for c in summary["cells"].values()], "diffs": summary["diffs"]}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("paths", nargs="+", help="results dir(s) or parent folder(s); optional LABEL=path")
    p.add_argument("--configs", default=",".join(FEEDBACK_ORDER),
                   help="comma list of configs to include ('all' for every config)")
    p.add_argument("--out", default="report")
    p.add_argument("--reps", type=int, default=2000)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--same-step", action="store_true",
                   help="also count calls emitted in the same model turn as the failure (not recommended)")
    a = p.parse_args(argv)

    dirs = []
    for spec in a.paths:
        label, _, path = spec.rpartition("=") if "=" in spec else (None, "", spec)
        found = find_result_dirs(Path(path).expanduser())
        if not found:
            print(f"warning: no traces/ folder under {path}", file=sys.stderr)
        dirs += [(label or None, d) for d in found]
    configs = [] if a.configs == "all" else [c.strip() for c in a.configs.split(",")]
    runs = load_runs(dirs, configs)
    if not runs:
        print("no matching traces found", file=sys.stderr)
        return 1

    main_s = summarize(runs, a.reps, a.seed, same_step=a.same_step)
    nolint = summarize(runs, a.reps, a.seed, exclude_lint=True, same_step=a.same_step)
    kinds, ktable = error_kinds(runs)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    md = render_markdown(main_s, nolint, kinds, ktable, dirs, a.reps)
    if plot(main_s, out / "repeat_rate.png"):
        md += "\n![repeat rate](repeat_rate.png)\n"
    (out / "report.md").write_text(md)
    (out / "summary.json").write_text(json.dumps(
        {"main": to_jsonable(main_s), "lint_excluded": to_jsonable(nolint)}, indent=2, default=str))
    print(md)
    print(f"wrote {out / 'report.md'}, {out / 'summary.json'}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
