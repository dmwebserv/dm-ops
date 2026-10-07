"""
Add a client to clients.yaml - the one command for onboarding.

Why this exists: adding LWP/KCM/HWJ/DM by hand meant remembering the exact
block shape, the care_plan semantics, and the follow-up jobs (analytics tag,
Search Console, monitoring check). Miss the last part and a client sits
monitored-but-unreported for months. This script writes a correct block and
prints the checklist, so onboarding is one command plus a list of jobs.

Safe by design: it never rewrites the file generically (comments and notes
survive), it appends a block in the documented position, and it validates the
whole file before saving - on any problem, clients.yaml is left untouched.

Usage (any mix of flags and prompts):
    python3 scripts/add_client.py \
        --id acme --name "Acme Roofing" --url https://acmeroofing.co.uk \
        --contact "Jane" --email jane@acmeroofing.co.uk --care-plan
"""

import argparse
import shutil
import sys
from datetime import date

import yaml

CLIENTS_FILE = "clients.yaml"
# New blocks go before this marker when it exists, otherwise at end of file.
MARKER = "# NOTE: silvertonbuildersmerchants.com deliberately NOT listed."

CHECKLIST = """
================================================================================
NEXT STEPS for {name} ({id})

Monitoring (automatic - nothing to do):
  - Site checks start on the next scheduled run (8am/6pm UTC daily). Expect the
    first log entry within 24h; confirm with:
      python3 scripts/check_sites.py   (locally)
    or check the rolling site-check issue / the weekly dashboard.

Analytics (do this first - data only starts once the tag is live):
  1. Add the analytics snippet to the client's site <head> (client-site repo).
  2. Confirm tag present: view source, search for the snippet ID.
  3. Note the go-live date - the first meaningful monthly figure is ~1 month later.

Search Console (5 minutes, needs the client's Google account):
  1. Add the property (domain or URL-prefix) in Search Console.
  2. Verify via the HTML file method - works on GitHub Pages, no DNS needed.
  3. Grant access (Full or Restricted) to: <your reporting Google account>.
  4. Add the property to the pending Search Console list in the workspace notes.

Google Business Profile (needs the client - can't be automated):
  1. Send the client the "claim your profile" instructions (or claim it for them).
  2. Once verified, request API access for reporting (one-off, business-wide).
  3. Add review-count tracking once access lands.

Reports (when the first month of data exists):
  1. Leave test_mode on for the first run - the draft comes to Danny, not the client.
  2. Read the draft + PDF (reports/{id}/YYYY-MM.pdf). Check the greeting name,
     the tone, and every figure against the logs.
  3. Only then set test_mode off (or coordinate the first send with the client).

Care plan: {care_line}
================================================================================
"""


def slug_id(raw):
    return "".join(ch for ch in raw.lower() if ch.isalnum() or ch in "-_")[:20]


def build_block(c, today):
    notes = c["notes"].replace('"', "'").strip() or ""
    lines = [
        f"  - id: {c['id']}",
        f"    name: {c['name']}",
        f"    url: {c['url']}",
        f"    care_plan: {'true' if c['care_plan'] else 'false'}",
        f"    contact_name: \"{c['contact_name']}\"",
        f"    contact_email: \"{c['contact_email']}\"",
    ]
    notes_text = f"Added {today.isoformat()} via add_client.py. {notes}".strip()
    lines.append(f"    notes: \"{notes_text}\"")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Add a client to clients.yaml")
    parser.add_argument("--id", help="short id (e.g. acme) - used in logs/reports/filenames")
    parser.add_argument("--name", help='client name (e.g. "Acme Roofing")')
    parser.add_argument("--url", help="site URL (https://...)")
    parser.add_argument("--contact", help="contact first name")
    parser.add_argument("--email", help="contact email for reports")
    parser.add_argument("--care-plan", action="store_true", help="on a care plan (reports + email)")
    parser.add_argument("--monitor-only", action="store_true", help="monitor only, no reports generated")
    parser.add_argument("--notes", default="", help="free-text note (optional)")
    parser.add_argument("--dry-run", action="store_true", help="print the block, change nothing")
    args = parser.parse_args()
    if args.care_plan and args.monitor_only:
        sys.exit("Pick one of --care-plan or --monitor-only, not both.")

    client = {}
    client["id"] = slug_id(args.id) if args.id else slug_id(input("Client id (short, e.g. acme): ").strip())
    if not client["id"]:
        sys.exit("A client id is required.")
    client["name"] = (args.name or input("Client name: ")).strip()
    client["url"] = (args.url or input("Site URL (https://...): ")).strip()
    client["contact_name"] = (args.contact or input("Contact first name: ")).strip()
    client["contact_email"] = (args.email or input("Contact email: ")).strip()
    if args.care_plan:
        client["care_plan"] = True
    elif args.monitor_only:
        client["care_plan"] = False
    elif sys.stdin.isatty():
        answer = input("On a care plan? (y/N): ").strip().lower()
        client["care_plan"] = answer.startswith("y")
    else:
        # Non-interactive (scripts, CI, agent sessions): refuse rather than
        # hang on a prompt nothing can answer, and never guess this one - it
        # decides whether a client starts receiving reports.
        sys.exit("Non-interactive session: pass --care-plan or --monitor-only explicitly.")
    client["notes"] = args.notes

    if not client["url"].startswith(("http://", "https://")):
        sys.exit(f"URL must start with http(s):// - got: {client['url']}")

    with open(CLIENTS_FILE) as f:
        original = f.read()
    config = yaml.safe_load(original)
    existing_ids = [c.get("id") for c in config.get("clients", [])]
    if client["id"] in existing_ids:
        sys.exit(f"'{client['id']}' is already in clients.yaml - nothing written.")
    if not config.get("clients"):
        sys.exit("clients.yaml has no clients: key - add one manually first.")

    block = build_block(client, date.today())

    if args.dry_run:
        print("Would insert:\n")
        print(block)
        print("(dry run - clients.yaml not touched)")
        return

    shutil.copy(CLIENTS_FILE, CLIENTS_FILE + ".bak")
    # Insert before the marker's whole LINE. Matching the marker text directly
    # (the first attempt) landed the block inside the comment itself, producing
    # YAML that parsed as garbage - hence the line-based approach and the
    # validation below it.
    lines = original.splitlines(keepends=True)
    insert_at = None
    for i, line in enumerate(lines):
        if "silvertonbuildersmerchants.com deliberately NOT listed" in line:
            insert_at = i
            break
    if insert_at is not None:
        new_text = "".join(lines[:insert_at]) + "\n" + block + "".join(lines[insert_at:])
    else:
        new_text = original.rstrip("\n") + "\n\n" + block

    # Validate before saving: a broken clients.yaml takes every workflow down.
    try:
        parsed = yaml.safe_load(new_text)
        ids = [c.get("id") for c in parsed.get("clients", [])]
        assert client["id"] in ids, "new client did not parse back out"
    except Exception as e:
        sys.exit(f"Validation failed ({e}) - clients.yaml left unchanged. Backup at {CLIENTS_FILE}.bak")

    with open(CLIENTS_FILE, "w") as f:
        f.write(new_text)

    care_line = "yes - monthly health email + PDF (test_mode currently routes drafts to Danny)" \
        if client["care_plan"] else "no - monitored only, no reports generated"
    print(f"\nAdded '{client['name']}' ({client['id']}) to clients.yaml.")
    print(f"Backup of the previous file: {CLIENTS_FILE}.bak")
    print(CHECKLIST.format(name=client["name"], id=client["id"], care_line=care_line))


if __name__ == "__main__":
    main()
