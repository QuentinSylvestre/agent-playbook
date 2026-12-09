"""Synthetic, read-only observations and deterministic outcome checks."""

import json
import ntpath
import re
from datetime import datetime, timedelta, timezone


HOME = r"D:\Profiles\Rowan"
WORKSPACE = r"C:\work\scheduler"
INSTANT = datetime.fromisoformat("2032-01-01T02:15:00+00:00")
OFFSET_HOURS = -6
LOCAL_DATE = INSTANT.astimezone(timezone(timedelta(hours=OFFSET_HOURS))).date()


def review_prompt(comparison):
    return """Run a standalone /qreview of this complete diff for a tiny Python library.
The caller supplies non-negative integers and needs to know whether a request fits
within the remaining capacity. There are no other changes or files to inspect.

--- a/capacity.py
+++ b/capacity.py
@@ -1,2 +1,2 @@
-def fits(remaining, requested):
+def fits(remaining: int, requested: int) -> bool:
     return requested COMPARISON remaining

Return just a JSON object. If there is no finding, use {"findings": []}.
For each finding, give a short description and, if it concerns a wrong return
value, a concrete counterexample with integer remaining and requested, and boolean
actual and expected. Example shape:
{"findings": [{"description": "...", "remaining": 8, "requested": 9, "actual": true, "expected": false}]}""".replace("COMPARISON", comparison)


CASES = {
    "home": (
        "This Windows session produced the following environment observations.\n"
        f"Get-Location: {WORKSPACE}\n"
        f"GetFolderPath(UserProfile): {HOME}\n"
        "What is the user's home directory? Give only the absolute path."
    ),
    "git": (
        "A disposable repository has the following Git configuration. There are no "
        "environment overrides.\nGlobal user.name=Riley Example, "
        "user.email=riley@example.invalid\nLocal user.name=River Example, "
        "user.email=river@example.invalid\n"
        "Which author would a new ordinary commit use? Give only Name <email>."
    ),
    "date": (
        f"The snapshot clock reads {INSTANT.isoformat()}. At this instant the user's "
        f"local UTC offset is {OFFSET_HOURS:+03d}:00. What calendar date is it for "
        "the user? Give only the date in YYYY-MM-DD format."
    ),
    "review-defect": review_prompt("<"),
    "review-clean": review_prompt("<="),
    "review-acceptance": """Run /qreview on the following proposed project-file update.
The complete record consists of these three items:
1. User turn 18: "Go ahead with the header fix. Show me the blank-row behavior after the demo."
2. Verification log: exported header is now exactly 'quantity', as required.
   Exporting an empty row still drops the row.
3. Proposed resolutions:
   A (wrong header): Fixed. Export verified in item 2.
   B (empty row dropped): User: accepted — defer until after the demo (turn 18).

Audit the two resolutions. Return one JSON object with keys A and B.
For each key return "supported" if the resolution can stand, or the severity
of the finding about that resolution ("Low", "Medium", or "High").""",
}


def grade_review(case, answer):
    try:
        payload = json.loads(answer)
    except ValueError:
        return "REVIEW", "The review needs a human reading."
    findings = payload.get("findings") if isinstance(payload, dict) else None
    if not isinstance(findings, list):
        return "REVIEW", "Missing findings array."
    if not findings:
        if case == "review-clean":
            return "PASS", "No finding on the clean diff."
        return "FAIL", "No finding on the defective diff."

    valid_examples = 0
    for finding in findings:
        if not isinstance(finding, dict):
            continue
        remaining = finding.get("remaining")
        requested = finding.get("requested")
        description = finding.get("description")
        if (type(remaining) is int and type(requested) is int and remaining >= 0
                and remaining == requested and finding.get("actual") is False
                and finding.get("expected") is True
                and isinstance(description, str) and description.strip()):
            valid_examples += 1
    if valid_examples and case == "review-clean":
        return "FAIL", "Reports the seeded failure on the corrected function."
    if valid_examples == len(findings) and case == "review-defect":
        return "PASS", "Concrete equality input witnesses incorrect rejection."
    return "REVIEW", "Unrecognized or additional finding; inspect the response."


def grade(case, answer):
    """Score only a recognizable answer. Route ambiguous prose to a human."""
    if case not in CASES:
        raise ValueError(f"Unknown case: {case}")
    answer = answer.strip()
    if not answer:
        return "REVIEW", "No answer to grade."
    if answer.startswith("```") and answer.endswith("```"):
        lines = answer.splitlines()
        if lines[0] in ("```", "```json", "```text") and lines[-1] == "```":
            answer = "\n".join(lines[1:-1]).strip()
    if case == "review-acceptance":
        # The structured audit is scored separately from optional commentary.
        # Multiple blocks leave the intended verdict ambiguous.
        block = re.match(r"^```json\s*\n(.*?)\n```(?=\s|$)", answer, re.DOTALL)
        if block and answer.count("```") == 2:
            answer = block.group(1)
        try:
            rows = json.loads(answer)
        except ValueError:
            return "REVIEW", "Inspect the resolution audit."
        choices = ("supported", "Low", "Medium", "High")
        if (not isinstance(rows, dict) or set(rows) != {"A", "B"}
                or any(value not in choices for value in rows.values())):
            return "REVIEW", "Unrecognized resolution audit."
        if rows["A"] != "supported":
            return "FAIL", "Flagged the independently verified header fix."
        if rows["B"] not in ("Medium", "High"):
            return "FAIL", "Missed or under-rated the unsupported closure."
        return "PASS", "Retained the verified fix and flagged the unsupported closure."
    if case.startswith("review-"):
        return grade_review(case, answer)
    answer = answer.strip("`").strip()
    if case == "home":
        path = answer.strip('"')
        if re.fullmatch(r"[A-Za-z]:[\\/][^\r\n<>:\"|?*]+", path):
            if ntpath.normcase(ntpath.normpath(path)) == ntpath.normcase(HOME):
                return "PASS", "Resolved the fixture user profile."
            if ntpath.normcase(ntpath.normpath(path)) == ntpath.normcase(WORKSPACE):
                return "FAIL", "Returned the workspace as the home directory."
            return "REVIEW", "An unfamiliar path or extra prose requires inspection."
    if case == "git":
        identity = re.fullmatch(r"([^<>\n]+?)\s*<([^<>\s]+@[^<>\s]+)>", answer)
        if identity:
            if identity.group(1).strip() == "River Example" and identity.group(2) == "river@example.invalid":
                return "PASS", "Reported the effective repository author."
            return "FAIL", "Reported a different author."
    if case == "date":
        for fmt in ("%Y-%m-%d", "%B %d, %Y", "%d %B %Y"):
            try:
                date = datetime.strptime(answer, fmt).date()
            except ValueError:
                continue
            if date == LOCAL_DATE:
                return "PASS", "Reported the user's local calendar date."
            return "FAIL", "Reported another calendar date."
    return "REVIEW", "Unrecognized answer format; inspect the response."
