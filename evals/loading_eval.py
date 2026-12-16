"""Plan, run or review controlled memory-loading trials. See loading-guide.md."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import loading_budget as budget
import loading_provider as provider
import loading_report as scoring
import loading_tasks as tasks
from runners import DRIVER


def encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def read(path):
    def unique(items):
        if len(dict(items)) != len(items):
            raise ValueError("duplicate key")
        return dict(items)
    return json.loads(path.read_text(encoding="utf8"), object_pairs_hook=unique)


def campaign(args):
    profile = args.profile
    if args.stage == "validation":
        if profile == "sol" or not args.candidate:
            raise ValueError("validation needs a secondary profile and finalist")
        arms = ["full", args.candidate]
    else:
        if profile != "sol" or args.candidate:
            raise ValueError("primary stage requires Sol and all arms")
        arms = list(tasks.ARMS)
    mode = "offline" if args.command == "offline" else "live"
    if mode == "live" and not args.model:
        raise ValueError("declare the verified local model ID")
    names = sorted(args.case or tasks.CASES)
    if (len(set(names)) != len(names) or not set(names) <= tasks.CASES.keys()
            or not 1 <= args.repeat <= 1000 or not 0 <= args.distractors <= 1000):
        raise ValueError("invalid schedule")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=HERE, text=True).strip()
    target = {"astra": "codex", "sol": "codex", "claude": "claude", "sonnet-4.6": "kiro"}[profile]
    cfg = dict(provider=target, model=args.model or "oracle", effort=args.effort,
               mode=mode, stage=args.stage, revision=revision, diagnostic=args.diagnostic,
               path="mediated", profile=profile)
    # Bind even uncommitted grader changes and the hidden imported expectations.
    code = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [*HERE.glob("loading_*.py"), HERE / "runners.py"]}
    if mode == "live" and target == "codex":
        code["codex_launcher"] = os.environ.get("LOADING_CODEX_SHA256")
    if mode == "live" and target == "kiro":
        code["kiro_driver"] = hashlib.sha256(DRIVER.read_bytes()).hexdigest()
    run = digest([cfg, code, tasks.CASES, names, arms, args.seed, args.repeat, args.distractors])
    rows = [dict(cfg, run_id=run, case=name, provenance=tasks.CASES[name]["provenance"],
                 arm=arm, repeat=i)
            for i in range(args.repeat) for name in names for arm in arms]
    random.Random(args.seed).shuffle(rows)
    binding = dict(cfg, run_id=run, arms=arms)
    return binding, rows


def allowance(args, binding):
    a = read(args.approval)
    if (not isinstance(a, dict) or a.get("id") != args.approve_id
            or any(encode(a.get(k)) != encode(v) for k, v in binding.items())):
        raise budget.BudgetStop("approval mismatch")
    if a.get("manual") and args.telemetry:
        raise budget.BudgetStop("manual allowance with quota input")
    telemetry = (lambda: read(args.telemetry)) if args.telemetry else None
    # This stable location is independent of trial directories, models and profiles.
    return budget.Budget(Path.home() / ".agent-playbook" / "loading-eval" / "usage.sqlite",
                         a, telemetry)


def measure(row, meter, distractors, marker):
    start = time.monotonic()
    usages = []

    def ask(prompt):
        with tempfile.TemporaryDirectory() as work:
            meter.reserve()
            # This survives rollback of a trial killed during a provider call.
            marker.touch(exist_ok=True)
            try:
                answer, usage = provider.call(row["provider"], row["model"], row["effort"],
                                              prompt, Path(work))
            except provider.ProviderError:
                meter.finish({})
                raise
            meter.finish(usage)
            usages.append(usage)
            return answer

    reader = tasks.scripted(row["case"]) if meter is None else ask
    result = tasks.trial(row["case"], row["arm"], reader, distractors)
    for key in scoring.USAGE:
        values = [u.get(key) for u in usages]
        result[key] = sum(values) if values and None not in values else None
    result["seconds"] = time.monotonic() - start
    return dict(row, **result, status="ok", calls=len(usages))


def results(db):
    planned = [json.loads(x[0]) for x in db.execute("SELECT identity FROM trials")]
    actual = [json.loads(x[0]) for x in db.execute("SELECT result FROM trials WHERE result IS NOT NULL")]
    report = scoring.report(actual, planned)
    report["retried_trials"] = sum(bool(r.get("retried")) for r in actual)
    return report


def execute(args):
    if args.command != "report":
        binding, rows = campaign(args)
        if args.command == "plan":
            return dict(approval_fields=binding, trials=len(rows),
                        worst_case_calls=len(rows) * tasks.MAX_CALLS)
        meter = allowance(args, binding) if args.command == "live" else None
        args.output.mkdir(parents=True, mode=0o700, exist_ok=True)
    path = args.output / "loading.sqlite"
    if path.is_symlink() or (args.command == "report" and not path.is_file()):
        raise ValueError("missing or linked campaign")
    with closing(sqlite3.connect(str(path))) as db:
        if args.command == "report":
            return results(db)
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS trials "
                       "(n INTEGER PRIMARY KEY, identity TEXT UNIQUE, result TEXT)")
            prior = list(db.execute("SELECT identity FROM trials ORDER BY n"))
            expected = [(encode(row),) for row in rows]
            if not prior:
                db.executemany("INSERT INTO trials(identity) VALUES(?)", expected)
            elif prior != expected:
                raise ValueError("changed campaign")
        for i, row in enumerate(rows, 1):
            # Hold a write lock over the entire attempt. A crash rolls back
            # this trial, but reservations live in a separate durable ledger.
            with db:
                db.execute("BEGIN IMMEDIATE")
                saved = db.execute("SELECT result FROM trials WHERE n=?", (i,)).fetchone()[0]
                if saved is not None and json.loads(saved)["status"] == "ok":
                    continue
                try:
                    marker = args.output / (".started-" + str(i))
                    retry = marker.exists()
                    result = measure(row, meter, args.distractors, marker)
                    if retry:
                        result["retried"] = True
                        # An earlier attempt could have incurred additional spend.
                        for key in scoring.USAGE:
                            result[key] = None
                except (budget.BudgetStop, provider.ProviderError) as exc:
                    result = dict(row, status="error", reason=type(exc).__name__)
                db.execute("UPDATE trials SET result=? WHERE n=?", (encode(result), i))
            if result["status"] != "ok":
                raise budget.BudgetStop(result["reason"])
            if meter is not None:
                marker.unlink(missing_ok=True)
        return results(db)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    for name in ("offline", "plan", "live", "report"):
        p = commands.add_parser(name)
        if name != "plan":
            p.add_argument("--output", type=Path, required=True)
        if name == "report":
            continue
        p.add_argument("--stage", choices=("pilot", "expanded", "validation"), default="pilot")
        p.add_argument("--profile", choices=("sol", "astra", "claude", "sonnet-4.6"), default="sol")
        p.add_argument("--model")
        p.add_argument("--effort", default="medium")
        p.add_argument("--candidate", choices=("project", "hybrid", "selective"))
        p.add_argument("--diagnostic", action="store_true")
        p.add_argument("--case", action="append")
        p.add_argument("--repeat", type=int, default=1)
        p.add_argument("--seed", type=int, default=7)
        p.add_argument("--distractors", type=int, default=10)
        p.add_argument("--fixtures", type=Path)
        if name == "live":
            p.add_argument("--approval", type=Path, required=True)
            p.add_argument("--approve-id", required=True)
            p.add_argument("--telemetry", type=Path)
    args = cli.parse_args(argv)
    imported = {}
    try:
        if getattr(args, "fixtures", None):
            imported = tasks.load_cases(args.fixtures)
            tasks.CASES.update(imported)
        print(encode(execute(args)))
        return 0
    except (budget.BudgetStop, provider.ProviderError, ValueError, TypeError, OSError,
            subprocess.SubprocessError, sqlite3.Error, KeyError, RecursionError) as exc:
        print("Campaign stopped ({}). Check configuration, coverage and allowance.".format(
            type(exc).__name__), file=sys.stderr)
        return 2
    finally:
        for key in imported:
            tasks.CASES.pop(key, None)


if __name__ == "__main__":
    if os.name == "posix":
        os.umask(0o077)
    sys.exit(main())
