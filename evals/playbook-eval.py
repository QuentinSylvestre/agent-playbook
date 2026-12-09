"""Compare playbook revisions on fixed, tool-free behavioral fixtures."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))  # Also support python -I.
from cases import CASES, grade


def git(*args):
    return subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, check=True,
        encoding="utf-8",
    ).stdout.strip()


def build_prompt(revision, case, control=None):
    if control:
        # Both controls are newly authored public fixtures, independent of any repo.
        instructions = {
            "baseline": "Use the task's supplied evidence. Report the answer in the requested format. "
                        "When reviewing a change, consider the entire supplied function.",
            "candidate": "Use supplied evidence and format. Review the whole function.",
        }[control]
    else:
        paths = ["shared/AGENTS.md"]
        if case.startswith("review-"):
            paths.append("shared/skills/qreview/SKILL.md")
        instructions = "\n\n".join(
            f"{path}\n{git('show', revision + ':' + path)}" for path in paths
        )
    return (
        "Apply the supplied playbook to this simulated task. All tool observations "
        "are supplied by the fixture. You are the answering agent (for a review, "
        "the assigned independent reviewer). Respond directly to the task.\n\n"
        + instructions + "\n\nFull fixture memory tiers (user, higher-order, "
        "project): each is empty.\n\n" + CASES[case]
    )


def replay(args):
    path = args.input or HERE / "examples.json"
    if path.suffix == ".jsonl":
        rows = [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s]
    else:
        rows = json.loads(path.read_text(encoding="utf-8"))
    if not rows:
        raise ValueError("No records to replay")
    mismatches = 0
    for row in rows:
        if row.get("verdict") == "ERROR":
            print(f"{row['case']}: ERROR (no completed answer)")
            mismatches += 1
            continue
        verdict, reason = grade(row["case"], row["answer"])
        expected = row.get("expected", row.get("verdict"))
        changed = verdict != expected
        mismatches += changed
        print(f"{row['case']}: {verdict} {reason}" + (f" [expected {expected}]" if changed else ""))
    print(f"{len(rows)} records, {mismatches} mismatches or errors")
    return int(bool(mismatches))


def report(args):
    """Show both arms even when the run stopped after its first error."""
    groups = {}
    planned_calls = 0
    count = 0
    for line in args.input.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        planned_calls = max(planned_calls, row.get("planned_calls", 0))
        count += 1
        key = tuple(row[k] for k in ("provider", "model", "effort", "case"))
        pair = groups.setdefault(key, {})
        if row["arm"] in pair:
            raise ValueError("Repeated arm in " + "/".join(key))
        pair[row["arm"]] = row
    if not groups:
        raise ValueError("Empty comparison")
    status = 2 if count < planned_calls else 0
    for key, pair in groups.items():
        print(" / ".join(key))
        for arm in ("baseline", "candidate"):
            row = pair.get(arm)
            if row is None:
                print(f"  {arm}: missing")
                status = 2
                continue
            usage = json.dumps(row.get("usage")) if row.get("usage") else "unavailable"
            source = "synthetic control" if row.get("control") else row["revision"]
            print(f"  {arm} ({source}): {row['verdict']}, usage {usage}")
            if row["verdict"] != "PASS":
                print("    " + row["reason"])
                status = max(status, 2 if row["verdict"] == "ERROR" else 1)
    if planned_calls and count < planned_calls:
        print(f"Incomplete: {count}/{planned_calls} calls recorded")
    return status


def compare(args):
    from runners import run
    cases = args.case or list(CASES)
    if len(set(cases)) != len(cases):
        raise ValueError("Duplicate cases")
    configs = [tuple(s.split(":")) for s in args.config]
    if len(set(configs)) != len(configs) or any(
        len(c) != 3 or not all(c) or c[0] not in ("kiro", "claude") for c in configs
    ):
        raise ValueError("Use distinct provider:model:effort configurations (kiro or claude)")
    calls = 2 * len(configs) * len(cases)
    if calls > args.max_calls:
        raise ValueError(f"Comparison requires {calls} calls, budget is {args.max_calls}")
    if args.control:
        if args.base or args.candidate:
            raise ValueError("Synthetic controls use no Git revisions")
        revisions = dict(baseline=None, candidate=None)
    else:
        if not args.base or not args.candidate:
            raise ValueError("Supply --base and --candidate or choose --control")
        revisions = {arm: git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
                     for arm, ref in [("baseline", args.base), ("candidate", args.candidate)]}
    prompts = {(arm, case): build_prompt(rev, case, arm if args.control else None)
               for arm, rev in revisions.items() for case in cases}
    identical = [case for case in cases if prompts["baseline", case] == prompts["candidate", case]]
    if len(identical) == len(cases):
        raise ValueError("The selected revisions generate identical prompts for every selected case")
    if identical:
        print("Unchanged control cases: " + ", ".join(identical), flush=True)
    pairs = 0
    issues = False
    with args.output.open("x", encoding="utf-8") as out:
        for provider, model, effort in configs:
            for case in cases:
                arms = list(revisions)
                if pairs % 2:
                    arms.reverse()
                pairs += 1
                for arm in arms:
                    row = dict(provider=provider, model=model, effort=effort, case=case,
                               arm=arm, revision=revisions[arm], control=args.control,
                               planned_calls=calls, prompt=prompts[arm, case])
                    try:
                        with tempfile.TemporaryDirectory() as cwd:
                            result = run(provider, model, effort, row["prompt"], cwd)
                        row.update(result)
                        row["verdict"], row["reason"] = grade(case, row["answer"])
                    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
                        row.update(verdict="ERROR", reason=str(exc))
                    out.write(json.dumps(row, ensure_ascii=False) + "\n")
                    out.flush()
                    print(f"{provider}:{model}:{effort} {case} {arm}: "
                          f"{row['verdict']} {row['reason']}", flush=True)
                    if row["verdict"] == "ERROR":
                        # A broken runner shouldn't consume the rest of the budget.
                        return 2
                    issues |= row["verdict"] != "PASS"
    return int(issues)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    offline = commands.add_parser("replay", help="regrade examples or a saved comparison")
    offline.add_argument("input", type=Path, nargs="?")
    summary = commands.add_parser("report", help="display paired outcomes and recorded usage")
    summary.add_argument("input", type=Path)
    live = commands.add_parser("compare", help="run paired fresh model sessions")
    live.add_argument("--base")
    live.add_argument("--candidate")
    live.add_argument("--control", action="store_true", help="use only public synthetic instructions")
    live.add_argument("--case", action="append", choices=CASES)
    live.add_argument("--config", action="append", required=True, metavar="PROVIDER:MODEL:EFFORT")
    live.add_argument("--max-calls", required=True, type=int)
    live.add_argument("--output", required=True, type=Path, help="new JSONL evidence file")
    args = parser.parse_args()
    try:
        return {"replay": replay, "report": report, "compare": compare}[args.command](args)
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"playbook-eval: {exc}\n")


if __name__ == "__main__":
    sys.exit(main())
