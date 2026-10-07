"""
Pull search performance from Google Search Console into the repo.

Why Search Console on top of Cloudflare: Cloudflare says how many people
visited; Search Console says what they typed to find the site, and how often
the site appeared in Google at all. That is the "are we becoming easier to
find" half of growth, and it is the half a small business owner actually
understands ("42 people found you by searching for 'painter in Rayleigh'").

Auth: a Google service account, shared on each client's Search Console
property. The JSON key lives in GitHub Secrets (GSC_SERVICE_ACCOUNT_JSON),
never in the repo. Each client's property string (a clients.yaml field) is the
exact site URL as Search Console shows it, either:

    "https://lwppaintingdecorating.co.uk/"   (URL-prefix property)
    "sc-domain:lwppaintingdecorating.co.uk"  (Domain property)

Data shape written to logs/search-console/history/<timestamp>.json and
latest.json, matching the analytics conventions:

    [{
      "id": "lwp",
      "fetched_at": "2026-10-08T09:02:11+00:00",
      "coverage_days": 28,          # days the API actually returned data for
      "clicks": 38,                 # None if not shared / no data returned
      "impressions": 412,
      "ctr": 9.2,                   # percent
      "position": 8.4,              # average position in search results
      "top_queries": [{"query": "painter rayleigh", "clicks": 6, "impressions": 88}, ...],
      "top_pages": [{"page": "/gallery.html", "clicks": 12, "impressions": 140}, ...],
      "period_start": "2026-09-11",
      "period_end": "2026-10-08",
      "notes": []
    }]

Deliberate design choices, same honesty rules as the analytics fetcher:
  - Figures are absent when unknown, never zero. A property not yet shared
    with the service account, or a site nobody has searched for yet, must not
    look like "0 clicks" - those mean different things to a business owner.
  - Every section is fetched independently; a rejected breakdown lands in
    notes and the rest of the payload still gets written.
  - Search Console data lags 2-3 days, which is why the report treats a short
    coverage window as normal rather than an error.
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone

import requests
import yaml

API = "https://www.googleapis.com/webmasters/v3"
SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]
DAYS_BACK = 28
# Google's reporting lag means the last couple of days are always partial or
# missing; asking for them anyway is fine (they simply come back empty), but
# coverage_days is measured from what actually arrives.
TOP_QUERIES = 10
TOP_PAGES = 10


def _service_account():
    """Credentials from the secret, or None when it is not configured yet.

    GOOGLE_SERVICE_ACCOUNT_JSON may be the raw JSON or base64-encoded (GitHub
    secrets are happier with one-line values; base64 survives copy-paste
    intact, so both are accepted).
    """
    raw = (os.environ.get("GSC_SERVICE_ACCOUNT_JSON") or "").strip()
    if not raw:
        return None
    if not raw.startswith("{"):
        import base64
        try:
            raw = base64.b64decode(raw).decode()
        except Exception:
            pass
    info = json.loads(raw)
    from google.oauth2 import service_account
    return service_account.Credentials.from_service_account_info(info, scopes=SCOPES)


def _access_token(creds):
    from google.auth.transport.requests import Request
    creds.refresh(Request())
    return creds.token


def _post(token, path, payload):
    resp = requests.post(
        f"{API}/{path}",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json=payload,
        timeout=60,
    )
    if resp.status_code == 403:
        raise RuntimeError("403 - the service account cannot see this property "
                           "(add its email as a user in Search Console)")
    if resp.status_code == 404:
        raise RuntimeError("404 - no such property (check the exact property "
                           "string in clients.yaml against Search Console)")
    resp.raise_for_status()
    return resp.json()


def _query(token, property_url, dimensions, since_s, until_s, row_limit=None):
    payload = {"startDate": since_s, "endDate": until_s, "dimensions": dimensions}
    if row_limit:
        payload["rowLimit"] = row_limit
    return _post(token, f"sites/{requests.utils.quote(property_url, safe='')}/searchAnalytics/query", payload)


def list_properties(token):
    """Everything the service account can see. Used for a friendlier error than
    a bare 403 when a property has not been shared yet."""
    resp = requests.get(f"{API}/sites", headers={"Authorization": f"Bearer {token}"}, timeout=30)
    resp.raise_for_status()
    return [s.get("siteUrl") for s in resp.json().get("siteEntry", [])]


def fetch_client(client, token, visible_properties):
    """All the search data for one client, or None when it has no property set."""
    property_url = ((client.get("search_console") or {}).get("property") or "").strip()
    if not property_url:
        return None

    until = datetime.now(timezone.utc).date() - timedelta(days=1)
    since = until - timedelta(days=DAYS_BACK)
    since_s, until_s = since.isoformat(), until.isoformat()

    result = {
        "id": client["id"],
        "property": property_url,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "period_start": since_s,
        "period_end": until_s,
        "coverage_days": 0,
        "clicks": None,
        "impressions": None,
        "ctr": None,
        "position": None,
        "top_queries": None,
        "top_pages": None,
        "notes": [],
    }

    if property_url not in visible_properties:
        result["notes"].append(
            "property not visible to the service account - share it in Search "
            "Console (Settings > Users and permissions > Add user)")
        return result

    # 1. Totals and the daily series - the backbone. Dimensions cover the window
    #    so coverage_days is measured, not assumed.
    try:
        rows = _query(token, property_url, ["date"], since_s, until_s)
        days = {r["keys"][0] for r in rows if r.get("keys")}
        result["coverage_days"] = len(days)
        if rows:
            result["clicks"] = sum(r.get("clicks", 0) for r in rows)
            result["impressions"] = sum(r.get("impressions", 0) for r in rows)
            total_impr = result["impressions"] or 0
            if total_impr:
                result["ctr"] = round(result["clicks"] / total_impr * 100, 1)
            # Position is an average of averages; weighted by impressions is the
            # honest way to combine daily values.
            weighted = sum(r.get("position", 0) * r.get("impressions", 0) for r in rows)
            result["position"] = round(weighted / total_impr, 1) if total_impr else None
    except Exception as e:
        result["notes"].append(f"totals unavailable: {e}")
        return result

    # 2. What people searched for.
    try:
        rows = _query(token, property_url, ["query"], since_s, until_s, row_limit=TOP_QUERIES)
        result["top_queries"] = [
            {"query": r["keys"][0], "clicks": r.get("clicks", 0),
             "impressions": r.get("impressions", 0)}
            for r in rows if r.get("keys")
        ]
    except Exception as e:
        result["notes"].append(f"query breakdown unavailable: {e}")

    # 3. Which pages earn the visits.
    try:
        rows = _query(token, property_url, ["page"], since_s, until_s, row_limit=TOP_PAGES)
        result["top_pages"] = [
            {"page": r["keys"][0], "clicks": r.get("clicks", 0),
             "impressions": r.get("impressions", 0)}
            for r in rows if r.get("keys")
        ]
    except Exception as e:
        result["notes"].append(f"page breakdown unavailable: {e}")

    return result


def main():
    creds = _service_account()
    if creds is None:
        print("GSC_SERVICE_ACCOUNT_JSON not set - nothing to fetch. "
              "(Add it as a GitHub secret once the service account exists.)", file=sys.stderr)
        return 0

    with open("clients.yaml") as f:
        config = yaml.safe_load(f)
    clients = config["clients"]

    try:
        token = _access_token(creds)
        visible = list_properties(token)
    except Exception as e:
        print(f"Google auth failed: {e}", file=sys.stderr)
        return 1

    if not visible:
        print("The service account can see no properties at all - it has not "
              "been added as a user on any of them yet.", file=sys.stderr)

    results = []
    for client in clients:
        r = fetch_client(client, token, visible)
        if r is None:
            print(f"[{client['id']}] no search_console.property configured - skipped",
                  file=sys.stderr)
            continue
        results.append(r)
        bits = []
        if r["clicks"] is not None:
            bits.append(f"clicks={r['clicks']}")
            bits.append(f"impressions={r['impressions']}")
            bits.append(f"days={r['coverage_days']}")
        if r["notes"]:
            bits.append("notes=" + " | ".join(r["notes"]))
        print(f"[{client['id']}] " + (" ".join(bits) if bits else "no data"))

    if not results:
        print("Nothing configured yet - no snapshot written.", file=sys.stderr)
        return 0

    os.makedirs("logs/search-console/history", exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M")
    with open(f"logs/search-console/history/{stamp}.json", "w") as f:
        json.dump(results, f, indent=2)
    with open("logs/search-console/latest.json", "w") as f:
        json.dump(results, f, indent=2)
    print(f"Wrote logs/search-console/history/{stamp}.json ({len(results)} client(s))",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
