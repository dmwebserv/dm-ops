"""
Daily site-check notifier.

Design: ONE rolling issue, not one per day.

The old behaviour opened a brand-new issue every single day it found anything,
which produced 70 near-identical open issues about the same two false-positive
links between 31 July and October 2026 - and never closed any of them when the
site was fine again. An alert system nobody can read is the same as no alert
system. This version:

  - Flagged, no open issue      -> open one.
  - Flagged, issue already open -> stay quiet unless the problem set HAS
                                   CHANGED since the last run (a hidden
                                   signature marker in the issue body records
                                   what was last reported), in which case the
                                   body is refreshed and one comment notes
                                   what changed.
  - All clear, issue open       -> comment the all-clear and close it.

Silence therefore means "nothing new" - matching the original "silence = all
clear" contract for the quiet case, but without losing the flag the moment
something changes.
"""

import hashlib
import json
import os
import requests
from datetime import datetime, timezone

GITHUB_TOKEN = os.environ["GITHUB_TOKEN"]
REPO = os.environ["GITHUB_REPOSITORY"]  # auto-provided by Actions
API = f"https://api.github.com/repos/{REPO}"
HEADERS = {
    "Authorization": f"token {GITHUB_TOKEN}",
    "Accept": "application/vnd.github+json",
}
LABEL = "site-check"
# Hidden marker storing what the last update reported, so a run can tell
# whether anything actually changed without trusting comment history.
SIG_MARKER = "<!-- site-check-signature: {sig} -->"


def issue_signature(flagged):
    """Stable fingerprint of the current problem set.

    Built from site id + status + error strings only - deliberately NOT the
    timestamp or response time, so an unchanged problem produces an unchanged
    signature and stays quiet.
    """
    parts = []
    for r in sorted(flagged, key=lambda x: x["id"]):
        parts.append("|".join([r["id"], r["status"], ";".join(sorted(r.get("errors", [])))]))
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]


def findings_body(flagged):
    """Human-readable issue body for the current problem set."""
    body_lines = []
    for r in flagged:
        body_lines.append(f"### {r['name']} ({r['status'].upper()})")
        for e in r["errors"]:
            body_lines.append(f"- {e}")
        if r.get("broken_links"):
            body_lines.append(f"  Broken links: {', '.join(l['url'] for l in r['broken_links'][:5])}")
        body_lines.append("")
    body_lines.append(f"_Last updated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}._")
    return "\n".join(body_lines)


def find_open_issues():
    resp = requests.get(
        f"{API}/issues",
        headers=HEADERS,
        params={"state": "open", "labels": LABEL, "per_page": 100},
    )
    resp.raise_for_status()
    return resp.json()


def main():
    with open("logs/latest.json") as f:
        results = json.load(f)

    flagged = [r for r in results if r["status"] != "ok"]
    open_issues = find_open_issues()

    # Use the most recently created open issue as the rolling one. If several
    # are open (e.g. left over from the old behaviour before this fix), the
    # extras are left alone deliberately - clearing that backlog is a one-off
    # manual decision, not something an automated run should do silently.
    rolling = open_issues[0] if open_issues else None

    if not flagged:
        if not rolling:
            print("All sites OK - no open issue, nothing to do.")
            return
        requests.post(
            f"{API}/issues/{rolling['number']}/comments",
            headers=HEADERS,
            json={"body": f"All clear as of {datetime.now(timezone.utc).strftime('%Y-%m-%d')} - every site is passing its checks again. Closing this issue; a new one will open automatically if anything is flagged in future."},
        ).raise_for_status()
        requests.patch(
            f"{API}/issues/{rolling['number']}", headers=HEADERS, json={"state": "closed"}
        ).raise_for_status()
        print(f"All sites OK - closed issue #{rolling['number']}.")
        return

    urgent = [r for r in flagged if r["status"] == "urgent"]
    title_prefix = "🔴 URGENT" if urgent else "🟡 Review needed"
    title = f"{title_prefix}: site check flagged {len(flagged)} issue(s)"
    signature = issue_signature(flagged)
    body = findings_body(flagged) + f"\n{SIG_MARKER.format(sig=signature)}"

    if rolling is None:
        resp = requests.post(
            f"{API}/issues",
            headers=HEADERS,
            json={"title": title, "body": body, "labels": [LABEL]},
        )
        resp.raise_for_status()
        print(f"Issue created: {resp.json()['html_url']}")
        return

    already_reported = SIG_MARKER.format(sig=signature) in (rolling.get("body") or "")
    title_differs = rolling.get("title") != title
    if already_reported and not title_differs:
        print(f"No change since last update - staying quiet (issue #{rolling['number']}).")
        return

    # Something changed: refresh the body and add one comment saying what.
    requests.patch(f"{API}/issues/{rolling['number']}", headers=HEADERS, json={"title": title, "body": body}).raise_for_status()
    change_note = "Status changed" if already_reported else "The problem set was updated"
    requests.post(
        f"{API}/issues/{rolling['number']}/comments",
        headers=HEADERS,
        json={"body": f"{change_note} on {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} - current status is in the issue description above."},
    ).raise_for_status()
    print(f"Issue #{rolling['number']} updated ({len(flagged)} flagged).")


if __name__ == "__main__":
    main()
