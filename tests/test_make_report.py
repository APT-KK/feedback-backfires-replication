"""Offline tests for analysis/make_report.py using hand-built traces in mini-harness's format."""
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))
import make_report as mr  # noqa: E402


def tc(step, name="edit_file", h="A", failed=False, error=None, path="a.py"):
    return {"event": "tool_call", "step": step, "name": name, "args": {"path": path},
            "args_hash": h, "failed": failed, "error": error, "blocked": False}


def write_run(root, cfg, task, run, events, model="qwen2.5-coder-7b-8k", passed=None, status="done"):
    tdir = root / "traces"
    tdir.mkdir(parents=True, exist_ok=True)
    tp = tdir / f"{cfg}__{task}__r{run}.jsonl"
    evs = [{"event": "run_start", "config": {"model": model}}] + events + [{"event": "run_end"}]
    tp.write_text("".join(json.dumps(e) + "\n" for e in evs))
    if passed is not None:
        # trace path recorded relative to the ORIGINAL location, like run_eval does
        rec = {"config": cfg, "task": task, "run": run, "passed": passed, "status": status,
               "trace": f"results/20261128-000000/traces/{tp.name}"}
        with (root / "results.jsonl").open("a") as f:
            f.write(json.dumps(rec) + "\n")
    return tp


def counts(events):
    return mr.run_counts(mr.actions_from_events(events))


def test_exact_and_within3():
    evs = [tc(1, h="A", failed=True, error="old_str not found"), tc(2, h="A"),
           tc(3, h="B", failed=True, error="x"), tc(4, h="C"), tc(5, h="D"), tc(6, h="B")]
    c = counts(evs)
    assert c["opps"] == 2 and c["exact"] == 1 and c["within3"] == 2


def test_delayed_repeat_counts_within3_only():
    c = counts([tc(1, h="A", failed=True, error="x"), tc(2, h="R"), tc(3, h="A")])
    assert (c["exact"], c["within3"]) == (0, 1)


def test_same_turn_call_is_not_a_response():
    # Two calls in one model turn: the second was generated before the error was visible.
    evs = [tc(1, h="A", failed=True, error="x"), tc(1, h="A"), tc(2, h="Z")]
    c = counts(evs)
    assert c["exact"] == 0 and c["same_turn_followers"] == 1
    assert mr.run_counts(mr.actions_from_events(evs), same_step=True)["exact"] == 1


def test_finish_attempt_is_a_non_repeat_action():
    evs = [tc(1, h="A", failed=True, error="x"),
           {"event": "verify", "step": 2, "passed": False},
           {"event": "finish", "step": 2, "verified": True},   # same attempt, must not double count
           tc(3, h="A")]
    acts = mr.actions_from_events(evs)
    assert [a["name"] for a in acts] == ["edit_file", "finish", "edit_file"]
    c = mr.run_counts(acts)
    assert (c["opps"], c["exact"], c["within3"]) == (1, 0, 1)


def test_failure_with_no_followup_is_not_an_opportunity():
    c = counts([tc(1, h="A", failed=True, error="x")])
    assert c["failures"] == 1 and c["opps"] == 0 and c["no_followup"] == 1


def test_lint_rejections_flagged_and_excludable():
    lint = "edit rejected: it would make a.py invalid Python (bad at line 1). The file was not changed."
    acts = mr.actions_from_events([tc(1, h="A", failed=True, error=lint), tc(2, h="A")])
    assert mr.run_counts(acts)["lint_failures"] == 1
    assert mr.run_counts(acts, exclude_lint=True)["opps"] == 0


def test_end_to_end_relocated_and_midrun(tmp_path):
    src = tmp_path / "results" / "20261128-000000"
    for r in range(3):
        write_run(src, "fb_verbatim", "01_x", r, [tc(1, h="A", failed=True, error="e"), tc(2, h="A")],
                  passed=False)
        write_run(src, "fb_abstract", "01_x", r, [tc(1, h="A", failed=True, error="e"), tc(2, h="B")],
                  passed=(r == 0))
    write_run(src, "baseline", "01_x", 0, [tc(1)], passed=True)       # filtered out by default
    # copy to data/7b like the repo layout: results.jsonl 'trace' paths no longer resolve
    shutil.copytree(src, tmp_path / "data" / "7b" / src.name)
    # a still-running folder: no results.jsonl and a half-written last line
    mid = tmp_path / "data" / "3b" / "20261129-000000"
    tp = write_run(mid, "fb_verbatim", "01_x", 0, [tc(1, h="A", failed=True, error="e"), tc(2, h="A")],
                   model="qwen2.5-coder-3b-8k")
    tp.write_text(tp.read_text() + '{"event": "tool_ca')

    out = tmp_path / "report"
    assert mr.main([str(tmp_path / "data"), "--out", str(out), "--reps", "200"]) == 0
    summ = json.loads((out / "summary.json").read_text())["main"]
    cells = {(c["model"], c["config"]): c for c in summ["cells"]}
    assert set(cells) == {("7B", "fb_verbatim"), ("7B", "fb_abstract"), ("3B", "fb_verbatim")}
    assert cells[("7B", "fb_verbatim")]["exact_rate"] == 1.0
    assert cells[("7B", "fb_abstract")]["exact_rate"] == 0.0
    assert cells[("7B", "fb_abstract")]["passed"] == 1 and cells[("7B", "fb_abstract")]["graded"] == 3
    assert cells[("3B", "fb_verbatim")]["graded"] == 0
    assert summ["diffs"]["7B"]["fb_abstract"]["exact"]["diff"] == -1.0
    assert "pending" in (out / "report.md").read_text()


def test_label_override(tmp_path):
    d = tmp_path / "r"
    write_run(d, "fb_verbatim", "01_x", 0, [tc(1, h="A", failed=True, error="e"), tc(2, h="A")])
    assert mr.load_runs([("Qwen-7B", d)], ["fb_verbatim"])[0]["model"] == "Qwen-7B"


def test_third_arm_gets_its_own_effect_row(tmp_path):
    d = tmp_path / "r"
    for r in range(2):
        write_run(d, "fb_verbatim", "01_x", r, [tc(1, h="A", failed=True, error="e"), tc(2, h="A")])
        write_run(d, "fb_hint", "01_x", r, [tc(1, h="A", failed=True, error="e"), tc(2, h="B")])
    out = tmp_path / "rep"
    assert mr.main([str(d), "--out", str(out), "--reps", "100"]) == 0
    summ = json.loads((out / "summary.json").read_text())["main"]
    assert summ["diffs"]["7B"]["fb_hint"]["exact"]["diff"] == -1.0
    assert "| 7B | fb_hint |" in (out / "report.md").read_text()
