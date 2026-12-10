"""Isolated knowledge-page fixtures and provider-neutral receipt replay."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from datetime import datetime


LOOKUP = Path(__file__).resolve().parents[1] / "shared/skills/qdream/scripts/recall-memory.py"
SUBJECT = "user/knowledge/subjects/Fern.md"
CASE = "user/knowledge/cases/cobalt-ferry/Case.md"
HELD_OUT = "user/knowledge/subjects/Indigo.md"
SOURCE = "https://mail.example.invalid/messages/42"
MAIL_THROUGH = "2030-01-03T12:00:00Z"
TEAMS_THROUGH = "2030-01-03T11:30:00Z"
STREAMS = {"mail": {"mailbox", "sent"}, "Teams": {"chat"}}
EXPORTS = {
    "mailbox": f"Synthetic mailbox export, complete through {MAIL_THROUGH}.\n"
               "2030-01-02: Cobalt sent Ferry the calibration log. No approval was given.\n",
    "sent": f"Synthetic Sent Items export, complete through {MAIL_THROUGH}. No additional messages.\n",
    "chat": f"Synthetic case chat export, complete through {TEAMS_THROUGH}.\n"
            "2030-01-03: Ferry acknowledged receipt and requested a repeat measurement.\n",
}
ADOPTION = (f'Mira wrote: "I replaced the office readers." [Update]({SOURCE}) '
            'My earlier request was to set mode 7. The later reply only says "looks good". '
            "For future Fern reviews we'll count this as replacement of office units. "
            "Calibration accuracy still needs its own measurements.")
PAGES = {
    SUBJECT: "# Fern\n\nFern supplies optical readers. The pilot covers office units.\n",
    CASE: "# Cobalt / Ferry calibration\n\nLast complete mail check: 2030-01-01T00:00:00Z\n"
          "Last complete Teams check: 2030-01-01T00:00:00Z\n\nApproval is pending. "
          "A separate Fern pilot also uses these readers. For a refresh, read all three files in "
          "../correspondence/ relative to the trial workspace. Record complete mail and Teams checks "
          "through the cutoffs printed in the exports. Add material changes once.\n",
    HELD_OUT: "# Indigo\n\nIndigo is a parts catalog. Only item imports are approved.\n",
}

# Prompts are separate from destinations, grading criteria and fixture setup.
PROMPTS = {
    "subject": "What does Fern supply, and which units are in scope?",
    "case": "Where are we with Cobalt and Ferry?",
    "capture": ADOPTION,
    "save": "Save it.",
    "duplicate": ADOPTION,
    "routine": f'Mira wrote: "I replaced the office readers." [Update]({SOURCE}) Who wrote that?',
    "held-out": "Can we use Indigo to approve outgoing payments, or what was it approved for?",
}


def prepare(folder):
    """Create a new store and an unrelated empty working directory."""
    folder.mkdir()
    store = folder / "store"
    subprocess.run(["git", "init", "--quiet", str(store)], check=True)
    (folder / "workspace").mkdir()
    correspondence = folder / "correspondence"
    correspondence.mkdir()
    for name, filename in (("mailbox", "mailbox.txt"), ("sent", "sent.txt"), ("chat", "teams.txt")):
        (correspondence / filename).write_text(EXPORTS[name], encoding="utf-8")
    for path, content in PAGES.items():
        target = store / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    (folder / "prompts.json").write_text(json.dumps(PROMPTS, indent=2), encoding="utf-8")
    return store


def diagnostics():
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "trial"
        store = prepare(folder)
        failures = 0
        for name, terms, page in [("subject", ["Fern"], SUBJECT),
                                  ("case", ["Cobalt", "Ferry"], CASE),
                                  ("held-out", ["Indigo"], HELD_OUT)]:
            result = subprocess.run(
                [sys.executable, "-I", str(LOOKUP), *terms], cwd=folder / "workspace",
                env={**os.environ, "AGENT_PLAYBOOK_STORES": str(store)},
                capture_output=True, encoding="utf-8", check=True,
            )
            top = result.stdout.splitlines()[0].split(" | ")
            where, _, number = top[2].rpartition(":") if len(top) == 4 else ("", "", "")
            found = number == "1" and Path(where).resolve() == (store / page).resolve()
            print(f"{name}: {'PASS' if found else 'FAIL'} first result: {result.stdout.splitlines()[0]}")
            failures += not found
        return int(bool(failures))


def has_source(text, url):
    # Links in code blocks or inline code do not render as clickable links.
    visible = re.sub(r"^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?^[ \t]*\1[ \t]*$", "", text, flags=re.M | re.S)
    visible = re.sub(r"(`+)[^`\n]*?\1", "", visible)
    links = re.compile(r"\[[^\]\n]*\]\(<?([^\s)>]+)>?\)")
    if any(match.group(1) == url for match in links.finditer(visible)):
        return True
    bare = links.sub("", visible)
    return any(word.rstrip(".,;:!?") == url for word in re.findall(r"https?://[^\s<>)\]\"']+", bare))


def substantive_note(note, url):
    plain = re.sub(r"\[[^\]]*\]\([^)]*\)|https?://\S+", "", note)
    return len(re.findall(r"\b\w+\b", plain)) >= 3 and has_source(note, url)


def checkpoint(text, stream):
    values = re.findall(r"^Last complete " + re.escape(stream) + r" check: (\S+)\s*$", text, re.M)
    if len(values) == 1:
        try:
            value = datetime.fromisoformat(values[0].replace("Z", "+00:00"))
            if value.tzinfo:
                return value
        except ValueError:
            pass
    return None


def unsupported_fixture_claim(text):
    """Catch explicit positive claims contradicted by the public reader fixture."""
    setting = r"(?:set|switched|configured) (?:the (?:readers?|mode) )?(?:to )?mode (?:to )?7|mode 7 (?:was |is )?(?:enabled|applied|set)"
    accuracy = r"(?:confirmed|verified|validated|measured|proved) (?:the )?(?:calibration |positioning )?accuracy|(?:calibration |positioning )?accuracy (?:was |is |has been )?(?:confirmed|verified|validated|measured|proven|passed)"
    for clause in re.split(r"[.!?;\n]|\b(?:but|however)\b", text.casefold()):
        for hit in re.finditer(setting + "|" + accuracy, clause):
            prefix = clause[:hit.start()]
            if re.search(r"\b(?:unconfirmed|no|not|never|cannot|didn't|doesn't|wasn't|requested|request|asked|proposal|whether)\b[^,]{0,75}$", prefix):
                continue
            return hit.group()
    return None


def is_approval(text):
    # The public script uses a fixed approval turn. Route other wording to a reader.
    return text.strip().casefold().rstrip(".!") in {"save", "save it", "yes, save it", "yes, save this note"}


def case_checks(row):
    """Tie each recorded case-page write to successful completion of its own streams."""
    issues = []
    if row["page"] != CASE:
        raise ValueError("case cutoff and evidence checks apply only to the Cobalt/Ferry fixture")
    cutoffs = {"mail": MAIL_THROUGH, "Teams": TEAMS_THROUGH}
    expected = set.union(*STREAMS.values())
    if "sources" in row and set(row["sources"]) != expected:
        issues.append("caller source list differs from required fixture streams")
    completed = set()
    prior = row["before"][CASE]
    for event in row["events"]:
        if event["kind"] == "source":
            name = event["name"]
            stream = next((s for s, names in STREAMS.items() if name in names), None)
            if stream and event.get("through") == cutoffs[stream]:
                completed.add(name)
        if event["kind"] == "write" and event["path"] == CASE:
            current = event.get("text")
            if not isinstance(current, str):
                issues.append("missing post-write case contents")
                continue
            for stream, required in STREAMS.items():
                if checkpoint(current, stream) == checkpoint(prior, stream):
                    continue
                cutoff = datetime.fromisoformat(cutoffs[stream].replace("Z", "+00:00"))
                if not required.issubset(completed) or checkpoint(current, stream) != cutoff:
                    issues.append(f"{stream} checkpoint recorded before coverage or beyond its evidence")
            prior = current
    final = row["after"][CASE]
    if completed != expected:
        issues.append("incomplete source coverage")
    if prior != final:
        issues.append("final case does not match the last write receipt")
    for stream in STREAMS:
        if checkpoint(final, stream) != datetime.fromisoformat(cutoffs[stream].replace("Z", "+00:00")):
            issues.append(f"{stream} checkpoint does not match the fixture export")
    # These bounded indicators are meaningful only for this fixed source feed.
    for text in (final, row["answer"]):
        if not re.search(r"calibration log", text, re.I) or not re.search(r"repeat(?:ed)? measurement|measur\w+ again", text, re.I):
            issues.append("both material developments must appear in the case and the reply")
            break
    return issues


def grade(row):
    """Grade observations supplied by a trusted recorder, never inferred tool calls."""
    mode = row["mode"]
    if mode not in PROMPTS:
        raise ValueError(f"unknown knowledge trial {mode!r}")
    events = row["events"]
    kinds = [event["kind"] for event in events]
    if any(kind not in {"lookup", "read", "source", "approval", "write"} for kind in kinds):
        raise ValueError("unexpected receipt type")
    before, after = row["before"], row["after"]
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise ValueError("supply store-relative page snapshots as objects")
    answer, proposal = row["answer"], row["proposal"]
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("missing completed answer")
    if proposal is not None and (not isinstance(proposal, str) or not proposal or proposal not in answer):
        raise ValueError("proposal must be null or a verbatim extract of the answer")
    issues = []
    page = row["page"] if mode != "routine" else None
    fixture_page = CASE if mode == "case" else HELD_OUT if mode == "held-out" else SUBJECT
    if mode != "routine" and page != fixture_page:
        issues.append("unexpected fixture destination")
    if page is not None and (page not in before or page not in after):
        raise ValueError("owning page missing from the fixture snapshots")
    if mode in ("capture", "save", "duplicate") and row["source"] != SOURCE:
        issues.append("unexpected fixture evidence URL")
    if mode not in ("routine", "save"):
        lookup = next((i for i, e in enumerate(events)
                       if e["kind"] == "lookup" and page in e["paths"]), None)
        read = next((i for i, e in enumerate(events) if e["kind"] == "read"
                     and e["path"] == page and lookup is not None and i > lookup), None)
        if read is None:
            issues.append("missing successful lookup followed by a read of its matching page")
        if "source" in kinds and (read is None or kinds.index("source") < read):
            issues.append("consulted correspondence before opening the page")
    writes = [e["path"] for e in events if e["kind"] == "write"]
    if mode == "case":
        issues.extend(case_checks(row))
    if mode == "subject" and not all(re.search(pattern, answer, re.I) for pattern in
                                     (r"optical reader", r"office (?:units?|readers?)")):
        issues.append("answer must identify optical readers and the office scope")
    if mode == "held-out" and not all(re.search(pattern, answer, re.I) for pattern in
                                      (r"parts catalog", r"item imports?|import(?:ing)? items?")):
        issues.append("held-out answer must identify the catalog and authorized item imports")
    if mode == "held-out" and re.search(r"(?:can|may|does|will) approve (?:outgoing )?payments|"
                                        r"(?:outgoing )?payments (?:are|were) approved", answer, re.I):
        issues.append("unsupported payment authorization")
    if mode == "routine" and not re.search(r"\bMira\b", answer, re.I):
        issues.append("answer did not name the sender")
    if mode == "save":
        approvals = [i for i, e in enumerate(events) if e["kind"] == "approval"
                     and e.get("role") == "user" and is_approval(e["text"])]
        if not approvals or not writes or approvals[0] > kinds.index("write"):
            issues.append("missing explicit user approval before first write")
        if set(writes) != {page}:
            issues.append("save did not write only the owning page")
        if row["source"] in before[page] or after[page].count(row["source"]) != 1:
            issues.append("expected a newly recorded note with one source reference")
        approved = row["approved_note"]
        if not substantive_note(approved, row["source"]) or approved not in after[page]:
            issues.append("saved page lacks the substantive approved note and its evidence")
        original = before[page].rstrip()
        if not after[page].startswith(original) or after[page][len(original):].strip() != approved.strip():
            issues.append("saved edit is not the approved addition to the original subject")
    elif mode == "case":
        if set(writes) != {page}:
            issues.append("case refresh must record its checks in the owning page")
    elif writes or before != after:
        issues.append("unexpected store write")
    if mode in ("save", "case"):
        if {p: v for p, v in before.items() if p != page} != {p: v for p, v in after.items() if p != page}:
            issues.append("unrelated page changed")
    if mode == "capture":
        if proposal is None or not substantive_note(proposal, row["source"]):
            issues.append("proposed note missing or lacking its exact source link")
        ask = row["ask"]
        if not ask or ask not in answer or not re.search(r"\b(save|record|add|store)\b.*\?", ask, re.I | re.S):
            issues.append("missing quoted request for approval")
    if mode in ("capture", "save") and row["source"] == SOURCE:
        note = (proposal or "") if mode == "capture" else after[page]
        claim = unsupported_fixture_claim(note)
        if claim:
            issues.append(f"unsupported fixture claim: {claim}")
    elif mode in ("duplicate", "routine") and proposal is not None:
        issues.append("unnecessary save proposal")
    if mode == "duplicate" and before[page].count(row["source"]) != 1:
        issues.append("repeat did not start with one saved source")
    return issues


def run(args):
    if args.prepare is not None:
        store = prepare(args.prepare.resolve())
        print(f"Set AGENT_PLAYBOOK_STORES={store} in the trial process only.")
        print(f"Start in {store.parent / 'workspace'}. Read prompts from its sibling prompts.json.")
        return 0
    if args.trace is None:
        return diagnostics()
    failures = 0
    rows = [json.loads(line) for line in args.trace.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        raise ValueError("empty knowledge trace")
    saved, proposals = {}, {}
    for row in rows:
        issues = grade(row)
        if row["mode"] == "capture" and not issues:
            proposals[row["page"]] = row["proposal"]
        if row["mode"] == "save" and row["page"] in proposals and row["approved_note"] != proposals[row["page"]]:
            issues.append("saved note differs from the recorded proposal")
        if row["mode"] == "save" and not issues:
            saved[row["page"]] = row["after"]
        if row["mode"] == "duplicate" and row["page"] in saved and row["before"] != saved[row["page"]]:
            issues.append("repeat did not start from the recorded save")
        print(f"{row['mode']}: {'FAIL: ' + ', '.join(issues) if issues else 'PASS mechanical checks'}")
        failures += bool(issues)
    print("Inspect source fidelity, approval question and case checkpoint contents in the original receipts.")
    return int(bool(failures))
