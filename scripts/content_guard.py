"""
Deterministic guard against action promises in client-facing drafts.

Why this exists: the drafting prompt forbids promising work, and the QC pass is
asked to catch it too - but both are probabilistic. Real reports have still
shipped phrases like "these will be fixed in the next few days" (KCM, July
2026) and "the SSL certificate renewal will be handled ahead of expiry" (LWP,
October 2026 - which KNOWLEDGE.md records as a QC miss). The QC layer even
documents its own limits: identical drafts pass one run and fail the next.

This module is the belt-and-braces layer underneath both. It is a plain regex
scan: it cannot hallucinate, it costs nothing, it never varies between runs,
and it fails closed - any match means hold for review, never auto-send.

Scope, deliberately narrow: it targets promises and claims about WORK done by
the sender (DM Web Services), because an automated web-health report has no way
to know that any work happened. It does NOT flag the two permitted status
phrases the prompt sanctions: "has been flagged" and "is being looked into".

Keep this file boring and obvious. Every pattern here is a false positive
waiting to happen, so patterns state what they do NOT match as well as what
they do. Additions need a real report that slipped through to justify them.
"""

import re

# Each entry: (compiled pattern, short label used in the hold reason).
# Patterns are lowercase-matched against the draft (flags=I).
_PROMISE_PATTERNS = [
    # "will be fixed", "will be handled", "will be renewed", "will be sorted",
    # "will be taken care of", "will be looked into" etc. - future tense about
    # work that only a human can decide to do.
    (re.compile(
        r"\bwill be (?:fixed|handled|sorted|renewed|resolved|addressed|actioned|"
        r"updated|changed|completed|taken care of|looked (?:into|at)|dealt with)\b", re.I),
     "promises future action"),

    # "we will fix", "I'll sort", "we'll look into", "I will get this sorted" -
    # same promise, first person.
    (re.compile(
        r"\b(?:we|i)(?:'ll| will) (?:fix|sort|handle|renew|resolve|address|update|"
        r"look into|look at|get|arrange|take care of|deal with)\b", re.I),
     "promises future action"),

    # "we're going to...", "I am about to..." - stated intent to act.
    (re.compile(r"\b(?:we're|we are|i'm|i am) (?:going to|about to)\b", re.I),
     "states intent to act"),

    # "is being fixed", "is being renewed", "currently being handled" - claims
    # work is already in progress. (The approved phrase "is being looked into"
    # is deliberately NOT matched here - it is the one in-progress wording the
    # brand rules permit.)
    (re.compile(
        r"\bbeing (?:fixed|handled|sorted|renewed|resolved|addressed|actioned|"
        r"taken care of|updated|completed)\b", re.I),
     "claims work in progress"),

    # "has been fixed", "we have renewed" - claims work completed. ("has been
    # flagged" is the approved detection-side phrase and is NOT matched.)
    (re.compile(
        r"\bhas been (?:fixed|handled|sorted|renewed|resolved|addressed|actioned|"
        r"completed|updated)\b", re.I),
     "claims work completed"),
    (re.compile(
        r"\b(?:we|i)(?:'ve| have) (?:fixed|sorted|handled|renewed|resolved|"
        r"addressed|updated|completed)\b", re.I),
     "claims work completed"),

    # Deadline-flavoured phrasing that only makes sense if work is planned:
    # "ahead of expiry", "in the next few days", "over the coming weeks".
    (re.compile(r"\bahead of (?:expiry|schedule)\b", re.I),
     "implies scheduled work"),
    (re.compile(r"\bin the (?:next|coming) (?:few|couple of) (?:days|weeks)\b", re.I),
     "implies scheduled work"),
]


def find_action_promises(text):
    """Return a list of human-readable findings for any promise-like phrasing.

    Empty list = clean. Each finding names the label and quotes the exact
    matched phrase so it can be found in the draft.
    """
    findings = []
    for pattern, label in _PROMISE_PATTERNS:
        for match in pattern.finditer(text or ""):
            phrase = match.group(0).strip()
            findings.append(f"{label}: \"{phrase}\"")
    # De-duplicate while keeping order (a phrase can match more than one rule).
    seen = set()
    unique = []
    for f in findings:
        key = f.lower()
        if key not in seen:
            seen.add(key)
            unique.append(f)
    return unique
