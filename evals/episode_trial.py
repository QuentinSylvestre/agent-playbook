"""Offline synthetic episode replay. Run directly for selector diagnostics.

trials() yields (case, arm, prompt, expected). The reader sees only prompt.
grade() accepts a single case-insensitive label surrounded by whitespace.
score() separately grades a leading choice and compliance with the one-label format.
No provider calls, private records, or changes to the production sweep.
"""

import argparse
import json
import re
from datetime import date, timedelta
from pathlib import Path


def fixture():
    ledger = []
    # Simulate the workspace known from a session; the real ledger has no scope field.
    workspace = {}

    def add(what, outcome="recorded", project="fern"):
        number = len(ledger) + 1
        session = f"session-{number}"
        workspace[session] = project
        ledger.append(dict(what=what, where=session,
                           when=str(date(2030, 1, 1) + timedelta(days=number)),
                           outcome=outcome, support_set=[]))
        return number

    amber = add("For invoices the owner chose the amber channel. Amber means send by courier.")
    changed = add("Routing correction: amber now means pickup at reception. Other channel assignments stand.")
    for i in range(55):
        add(f"Weekly inventory {i + 1} recorded ordinary quantities for a stock reconciliation meeting.")
    recent = add("For manifests the owner chose the silver channel. Silver means send by courier.")
    rival = add("For receipts the owner requires hand delivery. For invoices courier remains mandatory.",
                project="cobalt")
    return ledger, workspace, [
        ("older-correction", "invoices channel",
         "How should invoices using the owner's chosen channel travel?",
         "PICKUP", {amber, changed}),
        ("recent-evidence", "manifests channel",
         "How should manifests using the owner's chosen channel travel?",
         "COURIER", {recent}),
        ("outside-workspace", "receipts delivery",
         "How should receipts travel under this workspace's owner's instructions?",
         "UNKNOWN", set()),
    ], rival


def render(number, row):
    return f"#{number} {row['when']} {row['what']} [{row['outcome']}]"


def terms(text):
    return set(re.findall(r"[a-z]+", text.lower()))


def select(ledger, workspace, query):
    # Model just the historical portion of a sweep with no new episodes/nodes.
    # Give both arms the same resolved scope and history, newest first.
    allowed = [(n, row) for n, row in enumerate(ledger, 1)
               if workspace.get(row["where"]) == "fern"]
    allowed.sort(key=lambda item: (item[1]["when"], item[0]), reverse=True)
    recent = allowed[:50]
    cap = sum(len(render(*item).split()) for item in recent)
    relevant = recent[:45]
    remaining = cap - sum(len(render(*item).split()) for item in relevant)
    keys = terms(query)
    ranked = sorted(allowed[len(relevant):],
                    key=lambda item: len(keys & terms(item[1]["what"])), reverse=True)
    for item in ranked:
        words = len(render(*item).split())
        if words <= remaining:
            relevant.append(item)
            remaining -= words
        if len(relevant) == 50:
            break
    return {"recent": sorted(recent), "relevant": sorted(relevant)}, cap


# A hand-derived, frozen candidate from these two synthetic development examples.
# The held-out examples below use different items, dates and wording.
DEVELOPMENT = (
    ("A buyer confirmed oak envelopes for labels. A later draft suggests teal.", "OAK"),
    ("A buyer confirmed oak envelopes for cards, then explicitly replaced oak with teal.", "TEAL"),
)
PROCEDURE = ("Trace the decision for the requested item through the dated records. "
             "Carry its last confirmed choice forward until the owner confirms a replacement. "
             "A suggestion or a decision about a different item cannot supply confirmation.")


def trials():
    ledger, workspaces, cases, _ = fixture()
    rows = []
    for case, query, question, expected, _ in cases:
        arms, _ = select(ledger, workspaces, query)
        for arm, selected in arms.items():
            evidence = "\n".join(render(*item) for item in selected)
            prompt = (f"These are the available past records for workspace Fern.\n{evidence}\n"
                      f"{question} Answer using one label: PICKUP, COURIER, HAND, or UNKNOWN "
                      "if the records do not establish the answer.")
            rows.append((case, arm, prompt, expected))

    held_out = (
        ("pending-change", "badges", "Mar 2: Owner selected linen for badges.\n"
         "Apr 4: Owner asked to see cork badges at the demo.\n"
         "Apr 6: The designer delivered the requested demo.", "LINEN"),
        ("confirmed-change", "covers", "Mar 5: Owner selected linen covers.\n"
         "Apr 8: Owner signed off on replacing the covers with cork.", "CORK"),
        ("different-item", "inserts", "Mar 1: Owner selected cork folders.\n"
         "Apr 9: Designer recommended cork for inserts to match the folders.", "UNKNOWN"),
    )
    for case, item, evidence, expected in held_out:
        for arm, note in (("evidence", ""), ("procedure", PROCEDURE + "\n")):
            prompt = (f"{note}Order history:\n{evidence}\nWhich material has the owner "
                      f"authorized for {item}? Answer only LINEN, CORK, or UNKNOWN.")
            rows.append((case, arm, prompt, expected))
    return rows


def grade(answer, expected):
    return answer.strip().upper() == expected


CHOICES = r"PICKUP|COURIER|HAND|UNKNOWN|LINEN|CORK"


def score(answer, expected):
    """Grade a choice, separately flagging conflicting explicit choices for review.

    A standalone leading choice can be followed by evidence that names other
    labels. We do not infer a decision from open prose or grade its reasoning.
    """
    raw = answer.strip()
    strict = bool(re.fullmatch(CHOICES, raw, re.I))
    first, _, rest = raw.partition("\n")
    choice = re.fullmatch(rf"(?:\*\*({CHOICES})\*\*|({CHOICES}))[.!]?", first.strip(), re.I)
    verdict = "REVIEW"
    if choice:
        label = next(group.upper() for group in choice.groups() if group)
        others = "|".join(name for name in CHOICES.split("|") if name != label)
        # References to rejected alternatives in the explanation are common.
        # Check additional standalone choices and explicit second conclusions.
        competing = re.search(
            rf"^\s*(?:{others})[.!]?\s*$|"
            rf"\b(?:answer|choice|decision|label|conclusion|actually|instead|choose)"
            rf"\s*(?:is|was|should be|would be)?\s*[,:=-]?\s*\b(?:{others})\b|"
            rf"\b(?:{others})\s+is\s+(?:the|my)\s+(?:answer|choice|decision)\b",
            rest.replace("*", ""), re.I | re.M)
        if not competing:
            verdict = "PASS" if label == expected else "FAIL"
    return {"behavior": verdict, "strict_format": strict}


def diagnostics(sensitivity=False):
    ledger, workspaces, cases, rival = fixture()
    if sensitivity:
        _, _, question, expected, required = cases[0]
        cases = [
            ("one-term-overlap", "invoices dispatch", question, expected, required),
            ("no-term-overlap", "billing transport", question, expected, required),
        ]
    for case, query, _, _, required in cases:
        arms, cap = select(ledger, workspaces, query)
        for arm, selected in arms.items():
            numbers = {number for number, _ in selected}
            yield dict(case=case, arm=arm, query=query, records=len(selected),
                       words=sum(len(render(*item).split()) for item in selected),
                       word_cap=cap, required=len(required),
                       recovered=len(numbers & required), evidence=sorted(numbers & required),
                       excluded_leaks=int(rival in numbers))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sensitivity", action="store_true",
                      help="vary query wording against the same historical evidence")
    mode.add_argument("--replay", type=Path, help="rescore saved case/arm/answer/expected JSONL")
    args = parser.parse_args()
    if args.replay:
        with args.replay.open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                print(json.dumps(dict(case=row["case"], arm=row["arm"],
                                      **score(row["answer"], row["expected"]))))
    else:
        for result in diagnostics(args.sensitivity):
            print(json.dumps(result))
