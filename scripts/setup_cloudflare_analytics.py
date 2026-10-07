"""
Set up Cloudflare Web Analytics for every client, and wire the site tags back
into clients.yaml - so the manual dashboard work is one command, not four
repetitions of the same eight clicks.

Run it once Danny has a Cloudflare API token:

    export CLOUDFLARE_API_TOKEN=...
    export CLOUDFLARE_ACCOUNT_ID=...
    python3 scripts/setup_cloudflare_analytics.py            # creates missing sites, writes tags
    python3 scripts/setup_cloudflare_analytics.py --dry-run  # show what it would do

What it does, per client:
  1. GET  /accounts/{account_id}/rum/site_info/list   - is there already a site?
  2. POST /accounts/{account_id}/rum/site_info        - create one if not (host only,
     no zone_tag: these sites are on GitHub Pages, NOT proxied through Cloudflare,
     so they need the JavaScript snippet rather than automatic injection)
  3. write the returned site_tag into clients.yaml (validated before saving)

It also prints the exact snippet for GitHub Pages. The snippet itself goes into
the client sites by PR - this script only handles Cloudflare and the config.

Token needs: Account > Web Analytics:Edit and Account Analytics:Read.
"""

import argparse
import json
import os
import re
import shutil
import sys
from urllib.parse import urlparse

import requests
import yaml

API = "https://api.cloudflare.com/client/v4"


def _headers():
    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    if not token:
        sys.exit("CLOUDFLARE_API_TOKEN is not set. Create one at "
                 "dash.cloudflare.com > My Profile > API Tokens with "
                 "'Account > Web Analytics:Edit' and 'Account Analytics:Read'.")
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _check(resp, what):
    try:
        body = resp.json()
    except ValueError:
        raise RuntimeError(f"{what}: HTTP {resp.status_code}, unreadable response")
    if not body.get("success"):
        errors = "; ".join(e.get("message", "?") for e in body.get("errors", [])) or f"HTTP {resp.status_code}"
        raise RuntimeError(f"{what}: {errors}")
    return body["result"]


def list_sites(account):
    r = requests.get(f"{API}/accounts/{account}/rum/site_info/list", headers=_headers(), timeout=30)
    return _check(r, "listing Web Analytics sites")


def create_site(account, host):
    """Host-only (gray-clouded) site - these UK client domains are on IONOS DNS
    and served by GitHub Pages, so Cloudflare cannot inject the snippet itself."""
    r = requests.post(f"{API}/accounts/{account}/rum/site_info",
                      headers=_headers(), json={"host": host}, timeout=30)
    return _check(r, f"creating site for {host}")


def patch_clients_yaml(tags):
    """Write site tags into clients.yaml, validating before saving."""
    path = "clients.yaml"
    original = open(path).read()
    config = yaml.safe_load(original)
    changed = []

    for client in config.get("clients", []):
        tag = tags.get(client["id"])
        if not tag:
            continue
        if not client.get("analytics"):
            client["analytics"] = {}
        if client["analytics"].get("site_tag") == tag:
            continue
        client["analytics"]["site_tag"] = tag
        changed.append((client["id"], tag))

    if not changed:
        print("clients.yaml already has every site tag - nothing to write.")
        return []

    # Rewrite only the site_tag values, so comments and formatting survive.
    text = original
    for cid, tag in changed:
        pattern = re.compile(
            rf'(  - id: {re.escape(cid)}\n(?:    .*\n)*?    analytics:\n      site_tag: )(""|[^\n]*)'
        )
        new_text, n = pattern.subn(lambda m: m.group(1) + f'"{tag}"', text, count=1)
        if n == 0:
            print(f"  ! could not find the site_tag line for {cid} - skipping (add it manually: {tag})")
            continue
        text = new_text

    shutil.copy(path, path + ".bak")
    try:
        parsed = yaml.safe_load(text)
        for cid, tag in changed:
            c = next(x for x in parsed["clients"] if x["id"] == cid)
            assert c["analytics"]["site_tag"] == tag, f"{cid} tag did not parse back"
    except Exception as e:
        sys.exit(f"Validation failed ({e}) - clients.yaml left unchanged (backup at clients.yaml.bak)")

    open(path, "w").write(text)
    return changed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    if not account:
        sys.exit("CLOUDFLARE_ACCOUNT_ID is not set. It is the long hex string in the "
                 "Cloudflare dashboard URL: dash.cloudflare.com/<that part>/... "
                 "(also shown on the Web Analytics page).")

    config = yaml.safe_load(open("clients.yaml"))
    clients = config["clients"]
    print(f"Account: {account}")
    print(f"Clients: {', '.join(c['id'] for c in clients)}\n")

    existing = list_sites(account)
    by_host = {(s.get("host") or "").lower(): s for s in existing}
    print(f"Cloudflare already has {len(existing)} Web Analytics site(s) in this account.\n")

    tags = {}
    for client in clients:
        host = urlparse(client["url"]).hostname or ""
        host = host[4:] if host.startswith("www.") else host
        cid = client["id"]

        site = by_host.get(host.lower())
        if site:
            tags[cid] = site.get("site_tag")
            print(f"  {cid:6} {host:38} already set up  (tag {tags[cid]})")
            continue

        if args.dry_run:
            print(f"  {cid:6} {host:38} would create")
            continue

        try:
            created = create_site(account, host)
            tags[cid] = created.get("site_tag")
            print(f"  {cid:6} {host:38} created         (tag {tags[cid]})")
        except Exception as e:
            print(f"  {cid:6} {host:38} FAILED: {e}")

    if args.dry_run:
        print("\n(dry run - nothing created, clients.yaml untouched)")
        return

    changed = patch_clients_yaml(tags)
    if changed:
        print("\nWritten to clients.yaml:")
        for cid, tag in changed:
            print(f"  {cid}: {tag}")
        print("Backup of the previous file: clients.yaml.bak")

    print("""
--------------------------------------------------------------------------------
NEXT: add the snippet to each client site (a PR per site, from the repo sessions)

Each client's site needs this immediately before </body>, with their own tag:

  <script defer src="https://static.cloudflareinsights.com/beacon.min.js"
          data-cf-beacon='{"token": "<their-site-tag>"}'></script>

Sites are on GitHub Pages (not proxied through Cloudflare), so this manual step
is required - there is no automatic injection for them.
--------------------------------------------------------------------------------""")


if __name__ == "__main__":
    main()
