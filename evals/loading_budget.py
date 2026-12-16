"""One private SQLite ledger per local account pool, outside campaign outputs.

Manual allowance (absolute Unix timestamps, replace with a fresh expiry):
{"id":"pilot-1","run_id":"fixture-hash","provider":"codex","model":"MODEL",
 "stage":"pilot","effort":"medium","pool":"personal","max_calls":5,
 "expires_at":1900000000,"manual":true}

For measured capacity replace manual with windows, e.g.
{"windows":{"week":{"remaining":75,"share":0.2,"per_call":1,"reset_at":1900000000}}}
A telemetry callback supplies all windows in the same units before every call:
{"pool":"personal","observed_at":1899990000,
 "windows":{"week":{"remaining":74,"reset_at":1900000000}}}
Set per_call as a conservative upper bound. Reserve it even on interruptions.
Optional max_age in seconds defaults to 120. max_cost and cost_per_call together
require actual measured cost in consistent units, e.g. finish({"cost":0.03}).
Only use this cost ceiling with a Codex launcher that measures effective cost.
Claude and Kiro do not supply this metric. Missing or higher-than-reserved cost
blocks further calls under this approval, even after restart. Measured windows
share spend across approval IDs with the same pool, window name and reset.
Manual limits are per approval. Each new allowance requires explicit approval.
The coordinator verifies campaign identity and operator approval before use.
"""
from contextlib import contextmanager, closing
import json
import math
from pathlib import Path
import sqlite3
import time


class BudgetStop(RuntimeError):
    """Pause and checkpoint. No implicit fallback to a different allowance."""


HEADROOM = 480  # Max adapter timeout plus a margin for shutdown.


def check(condition, reason):
    if not condition:
        raise BudgetStop(reason)


def number(value, positive=False):
    check(type(value) in (int, float) and 0 <= value <= 1e100 and math.isfinite(value)
          and (not positive or value > 0), "invalid numeric limit or reading")
    return value


class Budget:
    def __init__(self, path, approval, telemetry=None):
        check(isinstance(approval, dict), "missing approval")
        try:
            self._binding = json.dumps(approval, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError):
            raise BudgetStop("invalid approval") from None
        a = self._approval = json.loads(self._binding)
        for field in ("id", "run_id", "stage", "provider", "model", "effort", "pool"):
            check(isinstance(a.get(field), str) and a[field].strip(), "missing " + field)
        check(a["stage"] in ("pilot", "expanded", "validation")
              and a["provider"] in ("codex", "kiro", "claude"), "invalid stage or provider")
        check(type(a.get("max_calls")) is int and a["max_calls"] > 0, "invalid call cap")
        number(a.get("expires_at"), True)
        if "max_cost" in a or "cost_per_call" in a:
            check(a["provider"] == "codex", "provider has no measured effective cost")
            number(a.get("max_cost"), True)
            number(a.get("cost_per_call"), True)
        if a.get("manual") is True:
            check("windows" not in a, "ambiguous manual approval")
        else:
            check(a.get("manual", False) is False and isinstance(a.get("windows"), dict)
                  and a["windows"] and callable(telemetry), "missing quota or manual allowance")
            number(a.get("max_age", 120), True)
        self._path = Path(path)
        self._telemetry = telemetry
        self._pending = False

    @contextmanager
    def _transaction(self):
        try:
            self._path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            check(not self._path.is_symlink(), "invalid ledger path")
            with closing(sqlite3.connect(str(self._path), timeout=2)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS approvals "
                           "(id TEXT PRIMARY KEY, binding TEXT, calls INTEGER, cost REAL, pending INTEGER)")
                db.execute("CREATE TABLE IF NOT EXISTS pools "
                           "(pool TEXT, name TEXT, reset REAL, spent REAL, sample REAL, "
                           "PRIMARY KEY(pool,name,reset))")
                yield db
        except (sqlite3.Error, OSError):
            raise BudgetStop("ledger unavailable") from None

    def _windows(self, db, now, reading):
        a = self._approval
        check(isinstance(reading, dict) and reading.get("pool") == a["pool"]
              and isinstance(reading.get("windows"), dict)
              and reading["windows"].keys() == a["windows"].keys(), "quota coverage changed")
        sample = number(reading.get("observed_at"), True)
        check(0 <= now - sample <= a.get("max_age", 120), "stale quota")
        for name, rule in a["windows"].items():
            current = reading["windows"][name]
            check(name and isinstance(rule, dict) and isinstance(current, dict), "invalid window")
            reset = number(rule.get("reset_at"), True)
            check(reset == number(current.get("reset_at"), True) and now + HEADROOM < reset,
                  "window changed or reset imminent")
            start = number(rule.get("remaining"), True)
            share = number(rule.get("share"), True)
            check(share <= 1, "invalid share")
            amount = number(rule.get("per_call"), True)
            left = number(current.get("remaining"))
            key = (a["pool"], name, reset)
            row = db.execute("SELECT spent,sample FROM pools WHERE pool=? AND name=? AND reset=?", key).fetchone()
            spent, previous = row or (0, 0)
            check(sample >= previous, "older quota snapshot")
            # Charge reservations across model changes, including calls telemetry
            # has not observed. Concurrent personal usage may further reduce room.
            spent = max(spent, start - left)
            check(spent + amount <= start * share, "quota share exhausted")
            db.execute("INSERT OR REPLACE INTO pools VALUES(?,?,?,?,?)", (*key, spent + amount, sample))

    def reserve(self):
        check(not self._pending, "unfinished local reservation")
        a = self._approval
        with self._transaction() as db:
            db.execute("INSERT OR IGNORE INTO approvals VALUES(?,?,0,0,0)", (a["id"], self._binding))
            binding, calls, cost, pending = db.execute(
                "SELECT binding,calls,cost,pending FROM approvals WHERE id=?", (a["id"],)).fetchone()
            check(binding == self._binding, "approval changed")
            check(calls < a["max_calls"], "call cap reached")
            if "max_cost" in a:
                check(not pending and cost + a["cost_per_call"] <= a["max_cost"],
                      "unmeasured cost or cost ceiling")
            if "windows" in a:
                try:
                    reading = self._telemetry()
                except Exception:
                    raise BudgetStop("quota unavailable") from None
                self._windows(db, time.time(), reading)
            check(time.time() + HEADROOM < a["expires_at"], "approval expired or deadline imminent")
            db.execute("UPDATE approvals SET calls=calls+1,pending=pending+1 WHERE id=?", (a["id"],))
        self._pending = True

    def finish(self, usage):
        check(self._pending, "no reservation")
        a = self._approval
        measured = 0
        if "max_cost" in a:
            # Consume the finish attempt before validating the receipt. Missing
            # or excessive cost leaves the committed reservation outstanding.
            self._pending = False
            measured = number(usage.get("cost") if isinstance(usage, dict) else None)
            check(measured <= a["cost_per_call"], "cost estimate exceeded")
        with self._transaction() as db:
            changed = db.execute("UPDATE approvals SET pending=pending-1,cost=cost+? "
                                 "WHERE id=? AND binding=? AND pending>0",
                                 (measured, a["id"], self._binding))
            check(changed.rowcount == 1, "reservation lost")
        self._pending = False
