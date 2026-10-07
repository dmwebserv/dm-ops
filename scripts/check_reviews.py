"""
Check each client's Google rating and review count via the Places API (New).

Why this exists: for a trade business, the Google star rating is often the
first thing a customer sees and the last thing they check before calling -
before the website, sometimes instead of it. A rating that slips, or a review
count that has not moved in three months, is a growth signal worth putting in
front of Danny weekly rather than discovering by accident.

Two levels of Google data, deliberately separated:
  - This script uses the Places API (New): rating, review count and address.
    Available to anyone with a Cloud project and billing enabled - no approval.
  - The Business Profile API gives calls, direction requests and full review
    text, but Google gates it behind an access request (see
    docs/GOOGLE-BUSINESS-PROFILE.md). If that is ever approved, it slots in
    beside this, same output shape.

Place IDs: if a client has `google_business.place_id` set in clients.yaml, that
is used. Otherwise the listing is resolved by text search from the client name
and area (kept in the same config block) and the resolved ID is reported in the
output so it can be pasted in to make future runs deterministic - no manual
Place ID hunting required.

Output, logs/reviews/history/<timestamp>.json and latest.json:

    [{
      "id": "lwp",
      "fetched_at": "2026-10-08T09:02:11+00:00",
      "place_id": "ChIJ...",
      "display_name": "LWP Painting & Decorating",
      "rating": 4.9,                 # None when Google has no rating yet
      "review_count": 23,            # None when unknown - never 0
      "address": "Clacton-on-Sea, Essex",
      "match": "configured|resolved",
      "candidates": [...],           # only when several listings match
      "notes": []
    }]

Honesty rules, same as every other fetcher here: a missing rating is absent,
never zero; a client with no config is skipped rather than guessed at; and a
Google refusal (API not enabled, bad key, quota) is reported as its real reason
so it can be fixed instead of quietly producing nothing.
"""

import json
import os
import sys
from datetime import datetime, timezone

import requests
import yaml

PLACES_TEXT_SEARCH = "https://places.googleapis.com/v1/places:searchText"
PLACES_DETAILS = "https://places.googleapis.com/v1/places/{place_id}"
SEARCH_FIELD_MASK = ("places.id,places.displayName,places.formattedAddress,"
                     "places.rating,places.userRatingCount,places.businessStatus")
DETAILS_FIELD_MASK = ("id,displayName,formattedAddress,rating,userRatingCount,"
                      "businessStatus,websiteUri")


def _key():
    return (os.environ.get("GOOGLE_PLACES_API_KEY") or "").strip()


def _explain(resp):
    """Turn a Google error body into something Danny could act on."""
    try:
        err = (resp.json() or {}).get("error") or {}
    except ValueError:
        return f"HTTP {resp.status_code}"
    msg = err.get("message") or f"HTTP {resp.status_code}"
    status = err.get("status") or ""
    low = msg.lower()
    # Google words this two ways: "has not been used in project ... or it is
    # disabled" and "is not enabled". Both mean the same fix.
    if "not enabled" in low or "disabled" in low or status == "SERVICE_DISABLED":
        return ("Places API (New) is not enabled on this Google Cloud project - "
                "enable it, then retry")
    if "API key not valid" in msg or status == "INVALID_ARGUMENT":
        return "the API key was rejected - check the key and that it allows Places API"
    if resp.status_code == 429:
        return "quota exceeded for this key"
    return msg


def _search(key, query):
    resp = requests.post(
        PLACES_TEXT_SEARCH,
        headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": SEARCH_FIELD_MASK,
                 "Content-Type": "application/json"},
        json={"textQuery": query, "maxResultCount": 5},
        timeout=30,
    )
    if resp.status_code != 200:
        raise RuntimeError(_explain(resp))
    return (resp.json() or {}).get("places") or []


def _details(key, place_id):
    resp = requests.get(
        PLACES_DETAILS.format(place_id=place_id),
        headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": DETAILS_FIELD_MASK},
        timeout=30,
    )
    if resp.status_code != 200:
        raise RuntimeError(_explain(resp))
    return resp.json() or {}


def _name_of(place):
    dn = place.get("displayName") or {}
    return dn.get("text") if isinstance(dn, dict) else str(dn or "")


def _pick_best(client_name, places):
    """Heuristic pick when no Place ID is configured.

    Deliberately conservative: prefer a listing whose name contains the
    business name (or vice versa) and which has reviews. Anything ambiguous
    still gets reported - with the other candidates - so a wrong guess is
    visible rather than silent.
    """
    import re

    def norm(s):
        return re.sub(r"[^a-z0-9 ]", " ", (s or "").lower()).split()

    want = set(norm(client_name))
    scored = []
    for p in places:
        have = set(norm(_name_of(p)))
        overlap = len(want & have) / max(1, len(want))
        reviews = p.get("userRatingCount") or 0
        scored.append((overlap, reviews, p))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    if not scored:
        return None, []
    return scored[0][2], [p for _, _, p in scored]


def check_client(client, key):
    """Rating and review count for one client, or None when not configured."""
    gb = client.get("google_business") or {}
    place_id = (gb.get("place_id") or "").strip()
    area = (gb.get("area") or "").strip()
    if not place_id and not area:
        return None

    result = {
        "id": client["id"],
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "place_id": place_id or None,
        "display_name": None,
        "rating": None,
        "review_count": None,
        "address": None,
        "match": "configured" if place_id else "resolved",
        "candidates": None,
        "notes": [],
    }

    try:
        if not place_id:
            # "Name, area" is the query a person would type; better matches
            # than name alone, which can hit a same-named business elsewhere.
            query = f"{client['name']}, {area}" if area else client["name"]
            places = _search(key, query)
            best, all_candidates = _pick_best(client["name"], places)
            if not best:
                result["notes"].append(f"no Google listing found for \"{query}\"")
                return result
            result["place_id"] = best.get("id")
            # Several plausible listings means the duplicate situation: the
            # reviews may be on a different one. Surface it, do not guess.
            strong = [p for p in all_candidates
                      if _name_of(p) and (p.get("userRatingCount") or 0) > 0]
            if len(strong) > 1:
                result["candidates"] = [
                    {"name": _name_of(p), "place_id": p.get("id"),
                     "reviews": p.get("userRatingCount"), "rating": p.get("rating")}
                    for p in strong[:5]
                ]
                result["notes"].append(
                    f"{len(strong)} Google listings match - reviews may sit on a "
                    "different one; confirm which listing to track")
            details = best
        else:
            details = _details(key, place_id)
    except Exception as e:
        result["notes"].append(str(e))
        return result

    result["display_name"] = _name_of(details) or None
    result["rating"] = details.get("rating")
    result["review_count"] = details.get("userRatingCount")
    result["address"] = details.get("formattedAddress")
    if details.get("businessStatus") and details["businessStatus"] != "OPERATIONAL":
        result["notes"].append(f"Google lists this business as {details['businessStatus'].lower()}")
    return result


def main():
    key = _key()
    if not key:
        print("GOOGLE_PLACES_API_KEY not set - nothing to fetch. (Add it as a "
              "GitHub secret once the Places API is enabled.)", file=sys.stderr)
        return 0

    with open("clients.yaml") as f:
        config = yaml.safe_load(f)
    clients = config["clients"]

    results = []
    for client in clients:
        r = check_client(client, key)
        if r is None:
            print(f"[{client['id']}] no google_business config - skipped", file=sys.stderr)
            continue
        results.append(r)
        bits = []
        if r["review_count"] is not None:
            bits.append(f"rating={r['rating']} reviews={r['review_count']}")
        if r["place_id"] and r["match"] == "resolved":
            bits.append(f"resolved place_id={r['place_id']}")
        if r["notes"]:
            bits.append("notes=" + " | ".join(r["notes"]))
        print(f"[{client['id']}] " + (" ".join(bits) if bits else "no data"), file=sys.stderr)

    if not results:
        print("Nothing configured yet - no snapshot written.", file=sys.stderr)
        return 0

    os.makedirs("logs/reviews/history", exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M")
    with open(f"logs/reviews/history/{stamp}.json", "w") as f:
        json.dump(results, f, indent=2)
    with open("logs/reviews/latest.json", "w") as f:
        json.dump(results, f, indent=2)
    print(f"Wrote logs/reviews/history/{stamp}.json ({len(results)} client(s))", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
