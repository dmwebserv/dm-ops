"""
Pull daily visitor analytics from Cloudflare Web Analytics into the repo.

Why Cloudflare: decided 7 Oct 2026. It is cookieless, so client sites never need
a consent banner and their privacy policies' "we don't use analytics cookies"
line stays true. It is free, and it is bot-filtered (the RUM dataset counts
humans). The one thing it cannot do is click-level events - which is why the
report measures enquiries as page views of thanks.html instead: the form's own
success page, on every client site, is the closest thing to a conversion count
that needs no cookie and no client-side event code.

Data shape written to logs/analytics/history/<timestamp>.json and latest.json:

    [{
      "id": "lwp",
      "fetched_at": "2026-10-08T09:02:11+00:00",
      "coverage_days": 14,                 # days actually returned by the API
      "pageviews": 312,
      "visits": 244,                       # None if the API did not provide it
      "enquiries": 7,                      # page views of the success page
      "top_pages": [{"path": "/", "views": 190}, ...],
      "top_sources": [{"source": "google.com", "views": 120}, ...],
      "devices": {"mobile": 210, "desktop": 90, "other": 12},
      "period_start": "2026-09-24",
      "period_end": "2026-10-07"
    }]

Deliberate design choices:
  - Every breakdown is fetched independently. If Cloudflare rejects one
    dimension (the RUM dataset differs slightly across plans/accounts), that
    field is simply absent from the output - never zero, because zero would be
    a lie about a client's traffic. Callers must treat "missing" as "unknown".
  - No site_tag configured means the client is skipped entirely and logged as
    such. A client who has no analytics yet must never show as "0 visitors".
  - The token lives in GitHub Secrets (CLOUDFLARE_API_TOKEN), never in the repo.
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone

import requests
import yaml

GRAPHQL_URL = "https://api.cloudflare.com/client/v4/graphql"
DAYS_BACK = 30
# Page views of this path are treated as enquiries - it is the form's success
# page on every client site (set as FormSubmit's _next). If a future site uses
# a different success path, add it here (or move to config if it ever varies).
ENQUIRY_PATHS = ("/thanks.html", "/thanks", "/thank-you.html")


def _graphql(token, query, variables):
    resp = requests.post(
        GRAPHQL_URL,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json={"query": query, "variables": variables},
        timeout=60,
    )
    resp.raise_for_status()
    body = resp.json()
    if body.get("errors"):
        raise RuntimeError("; ".join(e.get("message", "?") for e in body["errors"])[:400])
    return body.get("data") or {}


# Dimension names verified by schema introspection against the live API on
# 7 Oct 2026. Cloudflare's GraphQL rejects an unknown field per-query rather
# than failing the whole document, so a typo here does not crash anything - it
# silently empties one section of the report. That is exactly what happened
# with "path" (the real field is "requestPath"): top pages and the enquiry
# count both vanished into a note nobody reads. Fail loudly instead.
KNOWN_DIMENSIONS = {
    "date", "requestHost", "requestPath", "refererHost", "deviceType",
    "countryName", "browserEngine", "userAgentBrowser", "siteTag",
}


def _norm_path(p):
    """requestPath may carry a query string or fragment; enquiries must match
    the page itself. Also fills in a leading slash the API sometimes omits."""
    p = (p or "").split("?", 1)[0].split("#", 1)[0].strip()
    return p if p.startswith("/") else "/" + p


def _filter_block(account, site_tag, since, until, extra_dimensions=None):
    dims = ["date"] + list(extra_dimensions or [])
    unknown = [d for d in dims if d not in KNOWN_DIMENSIONS]
    if unknown:
        raise ValueError(
            f"unknown RUM dimension(s) {unknown} - check the live schema with an "
            f"introspection query before using one (see the comment above)")
    dim_str = ", ".join(dims)
    return f"""
      viewer {{
        accounts(filter: {{ accountTag: "{account}" }}) {{
          rumPageloadEventsAdaptiveGroups(
            limit: 5000
            orderBy: [count_DESC]
            filter: {{ siteTag: "{site_tag}", datetime_geq: "{since}", datetime_leq: "{until}" }}
          ) {{
            count
            dimensions {{ {dim_str} }}
          }}
        }}
      }}"""


def _run(client, account, site_tag, since, until, extra_dimensions=None):
    """One breakdown query. Returns the group list, or raises with the reason.

    Needs a token each call because the caller owns the retry/logging story;
    chatty but explicit, and this runs once a day.
    """
    token = os.environ["CLOUDFLARE_API_TOKEN"]
    query = "query { " + _filter_block(account, site_tag, since, until, extra_dimensions) + " }"
    data = _graphql(token, query, {})
    accounts = (data.get("viewer") or {}).get("accounts") or []
    if not accounts:
        raise RuntimeError("account not found for this token (check cloudflare_account_id)")
    return accounts[0].get("rumPageloadEventsAdaptiveGroups") or []


def fetch_client(client, account):
    """All the analytics for one client, or None if it has no site_tag yet."""
    site_tag = ((client.get("analytics") or {}).get("site_tag") or "").strip()
    if not site_tag:
        return None

    until = datetime.now(timezone.utc)
    since = until - timedelta(days=DAYS_BACK)
    since_s, until_s = since.strftime("%Y-%m-%dT%H:%M:%SZ"), until.strftime("%Y-%m-%dT%H:%M:%SZ")

    result = {
        "id": client["id"],
        "fetched_at": until.isoformat(),
        "period_start": since.strftime("%Y-%m-%d"),
        "period_end": until.strftime("%Y-%m-%d"),
        "pageviews": None, "visits": None, "enquiries": None,
        "top_pages": None, "top_sources": None, "devices": None,
        "coverage_days": 0,
        "notes": [],
    }

    # 1. Daily totals - the backbone. If this fails, there is nothing to report.
    try:
        daily = _run(client, account, site_tag, since_s, until_s, ["requestHost"])
        result["coverage_days"] = len({g["dimensions"].get("date") for g in daily if g.get("dimensions")})
        result["pageviews"] = sum(g.get("count", 0) for g in daily)
    except Exception as e:
        result["notes"].append(f"daily totals unavailable: {e}")
        return result

    # 2. Page paths - top pages, and the enquiry count (success-page views).
    try:
        by_path = _run(client, account, site_tag, since_s, until_s, ["requestPath"])
        paths = {}
        for g in by_path:
            p = (g.get("dimensions") or {}).get("requestPath") or ""
            paths[p] = paths.get(p, 0) + g.get("count", 0)
        result["top_pages"] = sorted(
            [{"path": p, "views": v} for p, v in paths.items()], key=lambda x: -x["views"]
        )[:8]
        result["enquiries"] = sum(
            v for p, v in paths.items() if _norm_path(p) in ENQUIRY_PATHS
        )
    except Exception as e:
        result["notes"].append(f"page breakdown unavailable: {e}")

    # 3. Referrers - "where visitors came from".
    try:
        by_ref = _run(client, account, site_tag, since_s, until_s, ["refererHost"])
        refs = {}
        for g in by_ref:
            r = (g.get("dimensions") or {}).get("refererHost") or "(direct)"
            refs[r] = refs.get(r, 0) + g.get("count", 0)
        result["top_sources"] = sorted(
            [{"source": s, "views": v} for s, v in refs.items()], key=lambda x: -x["views"]
        )[:6]
    except Exception as e:
        result["notes"].append(f"referrer breakdown unavailable: {e}")

    # 4. Devices - mobile vs desktop, the thing small businesses actually ask about.
    try:
        by_dev = _run(client, account, site_tag, since_s, until_s, ["deviceType"])
        devices = {}
        for g in by_dev:
            d = ((g.get("dimensions") or {}).get("deviceType") or "other").lower()
            devices[d] = devices.get(d, 0) + g.get("count", 0)
        result["devices"] = devices
    except Exception as e:
        result["notes"].append(f"device breakdown unavailable: {e}")

    # Visits if the account's dataset exposes them; absent otherwise (never 0).
    try:
        token = os.environ["CLOUDFLARE_API_TOKEN"]
        query = f"""query {{
          viewer {{ accounts(filter: {{ accountTag: "{account}" }}) {{
            rumPageloadEventsAdaptiveGroups(limit: 1, filter: {{ siteTag: "{site_tag}", datetime_geq: "{since_s}", datetime_leq: "{until_s}" }}) {{
              count
              sum {{ visits }}
            }}
          }} }}
        }}"""
        data = _graphql(token, query, {})
        groups = ((data.get("viewer") or {}).get("accounts") or [{}])[0].get("rumPageloadEventsAdaptiveGroups") or []
        if groups and groups[0].get("sum", {}).get("visits") is not None:
            result["visits"] = groups[0]["sum"]["visits"]
    except Exception:
        pass  # visits stay None - the report will simply not claim a visit count

    return result


def main():
    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    if not token:
        print("CLOUDFLARE_API_TOKEN not set - nothing to fetch. (Add it as a GitHub secret.)", file=sys.stderr)
        return 0

    with open("clients.yaml") as f:
        config = yaml.safe_load(f)
    account = ((config.get("business") or {}).get("cloudflare_account_id") or "").strip()
    if not account:
        print("business.cloudflare_account_id not set in clients.yaml - nothing to fetch.", file=sys.stderr)
        return 0

    results = []
    for client in config["clients"]:
        r = fetch_client(client, account)
        if r is None:
            print(f"[{client['id']}] no analytics.site_tag configured - skipped", file=sys.stderr)
            continue
        results.append(r)
        bits = [f"pageviews={r['pageviews']}", f"days={r['coverage_days']}"]
        if r["enquiries"] is not None:
            bits.append(f"enquiries={r['enquiries']}")
        if r["notes"]:
            bits.append("notes=" + " | ".join(r["notes"]))
        print(f"[{client['id']}] " + " ".join(bits), file=sys.stderr)

    if not results:
        print("No clients have analytics configured yet - writing nothing.", file=sys.stderr)
        return 0

    os.makedirs("logs/analytics/history", exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M")
    with open(f"logs/analytics/history/{stamp}.json", "w") as f:
        json.dump(results, f, indent=2)
    with open("logs/analytics/latest.json", "w") as f:
        json.dump(results, f, indent=2)
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
