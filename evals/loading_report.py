"""Offline paired comparisons. No policy changes or winner selection."""

from collections import Counter, defaultdict
from math import fsum, isfinite, log
from random import Random
from statistics import mean

CONFIG = ("run_id", "provider", "model", "effort", "stage", "revision", "mode", "path", "diagnostic")
FLAGS = ("success", "critical", "repeated", "clarification")
COUNTS = ("reads", "relevant_reads", "required", "recovered", "startup_chars", "fetched_chars")
USAGE = ("input_tokens", "cached_tokens", "output_tokens", "cost", "seconds", "api_equivalent_usd", "credits")
QUALITY = {"success": .02, "memory_ok": .03}
LIMITS = {"input_tokens": .85, "cost": .90, "seconds": 1.10}
ARMS = ("full", "project", "hybrid", "selective", "empty")


def _key(row):
    """Require an unambiguous trial identity even for failed calls."""
    key = tuple(row[k] for k in CONFIG)
    if (not all(isinstance(x, str) and x for x in key[:-1])
            or type(key[-1]) is not bool or row["arm"] not in ARMS
            or type(row["repeat"]) is not int or row["repeat"] < 0
            or row["provenance"] not in ("synthetic", "sanitized")
            or not isinstance(row["case"], str) or not row["case"]):
        raise ValueError("invalid trial identity")
    return key, row["arm"], (row["case"], row["repeat"], row["provenance"])


def _valid(row):
    if row.get("status") != "ok" or not all(type(row.get(k)) is bool for k in FLAGS):
        return False
    if "memory_ok" not in row or row["memory_ok"] is not None and type(row["memory_ok"]) is not bool:
        return False
    if any(type(row.get(k)) is not int or row[k] < 0 for k in COUNTS):
        return False
    for key in USAGE:
        x = row.get(key)
        if x is not None and (type(x) not in (float, int) or not isfinite(x) or x < 0):
            return False
    return row["relevant_reads"] <= row["reads"] and row["recovered"] <= row["required"]


def _mean(values):
    return mean(values) if values and None not in values else None


def _task_means(rows):
    tasks = defaultdict(list)
    for (case, _, _), row in rows.items():
        tasks[case].append(row)
    return {case: {key: _mean([r.get(key) for r in repeats])
                   for key in FLAGS + COUNTS + USAGE + ("memory_ok",)}
            for case, repeats in sorted(tasks.items())}


def _summary(tasks):
    if not tasks:
        return {}
    result = {}
    for key in FLAGS + COUNTS + USAGE + ("memory_ok",):
        values = [task[key] for task in tasks.values()]
        if key == "memory_ok":
            values = [v for v in values if v is not None]
        result[key] = _mean(values)
    for name, hits, denominator in (("precision", "relevant_reads", "reads"),
                                    ("recall", "recovered", "required")):
        result[name] = result[hits] / result[denominator] if result[denominator] else None
    return result


def _loss_bound(losses):
    """Upper 95% Chernoff bound for mean paired loss in [0,1], across independent tasks.

    Loss ignores gains, so the bound also bounds net deterioration. Even with
    no observed loss, the upper endpoint is 1 - .05**(1/n), never zero.
    """
    p = mean(losses)
    if p == 1:
        return 1.
    low, high = p, 1.
    for _ in range(45):
        q = (low + high) / 2
        if q == 1:
            break
        divergence = (1 - p) * log((1 - p) / (1 - q))
        if p:
            divergence += p * log(p / q)
        if len(losses) * divergence > log(20):
            high = q
        else:
            low = q
    return high


def _ratio_bound(pairs):
    """Paired task bootstrap upper percentile for ratio of means."""
    rng = Random(42)
    ratios = []
    for _ in range(1000):
        sample = rng.choices(pairs, k=len(pairs))
        total = fsum(x for x, _ in sample)
        if total <= 0:
            return None
        ratios.append(fsum(y for _, y in sample) / total)
    return sorted(ratios)[949]


def _compare(full, arm, informational):
    base, other = _task_means(full), _task_means(arm)
    # 'full' and 'arm' have exactly the same repeat identities at this point.
    result = {"tasks": len(base), "pairs": len(full)}
    failures, uncertain = [], []
    for key in ("critical", "repeated"):
        cases = sorted({k[0] for k in full if arm[k][key] and not full[k][key]})
        result["new_" + key] = cases
        if cases:
            failures.append(key)
    result["task_deltas"] = {}
    for case in base:
        result["task_deltas"][case] = {
            k: other[case][k] - base[case][k] if None not in (other[case][k], base[case][k]) else None
            for k in (*QUALITY, *LIMITS)}
    for key, tolerance in QUALITY.items():
        deltas = [d[key] for d in result["task_deltas"].values() if d[key] is not None]
        if not deltas:
            result[key] = None
            uncertain.append(key)
            continue
        loss = _loss_bound([max(0, -x) for x in deltas])
        result[key] = {"tasks": len(deltas), "delta": mean(deltas), "loss_upper95": loss}
        if mean(deltas) < -tolerance:
            failures.append(key)
        elif loss > tolerance:
            uncertain.append(key)
    for key, limit in LIMITS.items():
        pairs = [(base[c][key], other[c][key]) for c in base]
        if any(None in p for p in pairs) or not sum(x for x, _ in pairs):
            result[key] = None
            uncertain.append(key)
            continue
        ratio = fsum(y for _, y in pairs) / fsum(x for x, _ in pairs)
        upper = _ratio_bound(pairs)
        result[key] = {"ratio": ratio, "ratio_upper95": upper}
        if ratio > limit + 1e-12:
            failures.append(key)
        elif upper is None or upper > limit + 1e-12:
            uncertain.append(key)
    result.update(failed=failures, uncertain=uncertain)
    result["status"] = ("informational" if informational else "threshold_miss" if failures else
                        "inconclusive" if uncertain else "review_required")
    return result


def _consistent_rubrics(full, other):
    """Require unchanged task identity and memory applicability across repeats and arms."""
    seen = {}
    for records in (full, other):
        for (case, _, provenance), row in records.items():
            rubric = provenance, row["memory_ok"] is None, row["required"]
            if seen.setdefault(case, rubric) != rubric:
                return False
    return True


def report(rows, planned=None):
    """Compare each non-control candidate against full in its own configuration.

    planned contains identity fields only. Missing manifests allow descriptive
    statistics, never a favorable comparison. Exclude duplicate runs entirely.
    """
    expected, actual = defaultdict(Counter), defaultdict(lambda: defaultdict(list))
    for row in planned or ():
        group, arm, identity = _key(row)
        expected[group][arm, identity] += 1
    for row in rows:
        group, arm, identity = _key(row)
        actual[group][arm, identity].append(row)
    groups = []
    for group in sorted(expected.keys() | actual.keys()):
        config = dict(zip(CONFIG, group))
        informational = (config["provider"] not in ("claude", "codex") or config["mode"] != "live"
                         or config["diagnostic"] or config["path"] != "mediated")
        coverage, arms, usable = {}, {}, {}
        keys = expected[group].keys() | actual[group].keys()
        for arm in sorted({a for a, _ in keys}):
            stats = Counter()
            usable[arm] = {}
            for a, identity in keys:
                if a != arm:
                    continue
                want = expected[group][a, identity]
                runs = actual[group][a, identity]
                if not want:
                    stats["unplanned"] += 1
                if not runs:
                    stats["missing"] += 1
                elif want > 1 or len(runs) > 1:
                    stats["duplicate"] += 1
                elif not _valid(runs[0]):
                    stats["error"] += 1
                elif want or planned is None:
                    usable[arm][identity] = runs[0]
            coverage[arm] = dict(stats)
            arms[arm] = _summary(_task_means(usable[arm]))
        comparisons = {}
        for arm in sorted(set(arms) - {"full", "empty"}):
            full = usable.get("full", {})
            if (not full or coverage["full"] or coverage[arm] or full.keys() != usable[arm].keys()
                    or not _consistent_rubrics(full, usable[arm])):
                comparisons[arm] = {"status": "inconclusive", "reason": "incomplete or mismatched coverage"}
            else:
                comparisons[arm] = _compare(full, usable[arm], informational)
        groups.append(dict(config, informational=informational, coverage=coverage, arms=arms,
                           comparisons=comparisons))
    return {"groups": groups, "method": (
        "Arm means cover valid unique observations. Match all planned repeats within each task. "
        "Weight tasks equally. Quality deltas are candidate minus full. Resource ratios divide "
        "task means by baseline means. Marginal one-sided 95% bounds assume independent "
        "representative tasks: conservative Chernoff for quality losses and approximate paired "
        "bootstrap for resource ratios. No multiple-comparison correction or automatic adoption.")}
