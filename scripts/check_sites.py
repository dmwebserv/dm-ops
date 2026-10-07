import yaml
import requests
import ssl
import socket
import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlparse, urljoin

from check_filters import is_ignorable_link

def check_ssl_expiry(hostname):
    ctx = ssl.create_default_context()
    with socket.create_connection((hostname, 443), timeout=10) as sock:
        with ctx.wrap_socket(sock, server_hostname=hostname) as ssock:
            cert = ssock.getpeercert()
            expiry = datetime.strptime(cert['notAfter'], '%b %d %H:%M:%S %Y %Z')
            return (expiry.replace(tzinfo=timezone.utc) - datetime.now(timezone.utc)).days

def extract_links(html, base_url):
    hrefs = re.findall(r'href=["\']([^"\']+)["\']', html)
    links = set()
    for h in hrefs:
        if h.startswith('#') or h.startswith('mailto:') or h.startswith('tel:') or h.startswith('javascript:'):
            continue
        links.add(urljoin(base_url, h))
    return links

def check_links(base_url, html):
    broken = []
    links = extract_links(html, base_url)
    # Same-domain only, minus links that fail automated checks by design
    # (Cloudflare email protection and friends - see check_filters.py).
    same_site = [
        l for l in links
        if urlparse(l).hostname == urlparse(base_url).hostname and not is_ignorable_link(l)
    ]
    for link in list(same_site)[:30]:  # cap to keep runtime/cost sane
        try:
            r = requests.head(link, timeout=8, allow_redirects=True)
            if r.status_code >= 400:
                r = requests.get(link, timeout=8)  # some servers reject HEAD
            if r.status_code >= 400:
                broken.append({"url": link, "status": r.status_code})
        except requests.exceptions.RequestException:
            broken.append({"url": link, "status": "unreachable"})
    return broken

def fetch_homepage(url, attempts=3, timeout=15, pause_seconds=20):
    """Fetch the homepage, retrying transient failures before giving up.

    A single blip (DNS hiccup, a moment of 502 from the host) used to be enough
    to mark a client site unreachable: an "urgent" alert raised, and that day
    counted as downtime in the monthly uptime figure. Retrying twice before
    declaring a problem keeps false alarms out of both.

    Returns (response, None) on success, or (None, last_error) if every attempt
    failed. Only connection-level failures and 5xx responses are retried - a
    404 on the homepage is a real finding, not a flake, and is returned as-is.
    """
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            r = requests.get(url, timeout=timeout)
            if r.status_code < 500:
                return r, None
            last_error = f"Server error: {r.status_code}"
        except requests.exceptions.RequestException as e:
            last_error = str(e)
        if attempt < attempts:
            print(f"  attempt {attempt}/{attempts} failed for {url} ({last_error}) - retrying in {pause_seconds}s")
            time.sleep(pause_seconds)
    return None, last_error


def _extract_attr(tag_html, attr_name):
    """Extract an attribute value from a single tag's HTML, order-independent."""
    m = re.search(rf'{attr_name}\s*=\s*["\']([^"\']*)["\']', tag_html, re.IGNORECASE)
    return m.group(1).strip() if m else None


def check_forms(html, base_url):
    """Check the enquiry form, not just its existence.

    The old check counted <form> tags - which proves a form is PRESENT, not
    that an enquiry would go anywhere. This walks one level deeper:
      - the action endpoint is HTTPS and reachable;
      - the success page (_next) exists and returns 200, so visitors who
        enquire don't land on a 404 after filling the form in.

    It deliberately NEVER submits the form. A GET of the endpoint is inert;
    a real submission would put a test enquiry in the client's inbox, which is
    a client-communication policy decision, not a monitoring script's call.

    What it still cannot prove: that submissions actually DELETE. That needs a
    real submission (see OPERATING-GUIDE "Known limits").
    """
    info = {
        "found": False, "count": 0,
        "action": None, "action_reachable": None,
        "success_page_ok": None, "issues": [],
    }
    form_tags = re.findall(r'<form\b[^>]*>', html, re.IGNORECASE)
    if not form_tags:
        return info
    info["found"] = True
    info["count"] = len(form_tags)

    action = _extract_attr(form_tags[0], "action")
    if not action:
        info["issues"].append("Enquiry form has no action attribute - it may not send anywhere.")
        return info

    action_url = urljoin(base_url, action)
    info["action"] = action_url

    if urlparse(action_url).scheme != "https":
        info["issues"].append("Enquiry form endpoint is not HTTPS - browsers may warn visitors about an insecure form.")

    try:
        r = requests.get(action_url, timeout=10, allow_redirects=True)
        info["action_reachable"] = r.status_code < 400
        if not info["action_reachable"]:
            info["issues"].append(f"Enquiry form endpoint responded {r.status_code} - submissions may not be delivered.")
    except requests.exceptions.RequestException:
        info["action_reachable"] = False
        info["issues"].append("Enquiry form endpoint could not be reached - submissions may not be delivered.")

    next_tag = re.search(r'<input[^>]*name=["\']_next["\'][^>]*>', html, re.IGNORECASE)
    next_value = _extract_attr(next_tag.group(0), "value") if next_tag else None
    if not next_value:
        info["issues"].append("Enquiry form has no success page configured - visitors see a generic page after enquiring.")
        return info

    success_url = urljoin(base_url, next_value)
    try:
        r2 = requests.get(success_url, timeout=10, allow_redirects=True)
        info["success_page_ok"] = r2.status_code == 200
        if not info["success_page_ok"]:
            info["issues"].append(f"Enquiry form success page returns {r2.status_code} - visitors would hit a dead end after enquiring.")
    except requests.exceptions.RequestException:
        info["success_page_ok"] = False
        info["issues"].append("Enquiry form success page could not be reached - visitors would hit a dead end after enquiring.")

    return info


def check_domain_expiry(hostname):
    """Days until the domain registration expires, via RDAP - or None if the
    registry can't be reached / doesn't publish expiry over RDAP.

    Worth monitoring because it is the one failure mode with no warning and no
    recovery: unlike SSL (browsers warn) or a dead link (one page affected), a
    lapsed domain takes the whole site, email and all, off the internet. Until
    this check existed, nothing in the system looked at it.
    """
    host = hostname.lower()
    if host.startswith("www."):
        host = host[4:]
    try:
        r = requests.get(f"https://rdap.org/domain/{host}", timeout=15, allow_redirects=True)
        r.raise_for_status()
        for event in r.json().get("events", []):
            if event.get("eventAction") == "expiration":
                expires = datetime.fromisoformat(event["eventDate"].replace("Z", "+00:00"))
                return (expires - datetime.now(timezone.utc)).days
    except Exception:
        return None
    return None


def ping_heartbeat(url):
    """Optional external heartbeat ping (e.g. a healthchecks.io URL).

    Covers the one failure nothing else can: the automation itself stopping.
    If Actions is disabled, paused, or broken, no checks run and no alert is
    raised - silence looks exactly like "everything is fine". An external
    service that expects a ping and doesn't get one can tell the difference.
    Configured via business.heartbeat_url in clients.yaml; skipped if unset.
    """
    try:
        requests.get(url, timeout=10)
        print("Heartbeat ping sent.")
    except requests.exceptions.RequestException as e:
        # Not a client-site problem - the external monitor will notice the
        # missing ping itself, so just record it here.
        print(f"Heartbeat ping failed (external monitor will notice): {e}")


def check_site(client):
    url = client['url']
    hostname = urlparse(url).hostname
    result = {
        "id": client['id'], "name": client['name'], "url": url,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "status": "ok", "http_status": None, "response_time_ms": None,
        "ssl_days_left": None, "domain_days_left": None,
        "broken_links": [], "form_check": None,
        "errors": []
    }
    html = ""
    r, fetch_error = fetch_homepage(url)
    if r is None:
        result["status"] = "urgent"; result["errors"].append(f"Site unreachable: {fetch_error}")
        return result  # nothing else to check if the site itself is down
    result["http_status"] = r.status_code
    result["response_time_ms"] = int(r.elapsed.total_seconds() * 1000)
    html = r.text
    if r.status_code >= 500:
        result["status"] = "urgent"; result["errors"].append(f"Server error: {r.status_code}")
    elif r.status_code >= 400:
        result["status"] = "needs_review"; result["errors"].append(f"Client error: {r.status_code}")

    try:
        days_left = check_ssl_expiry(hostname)
        result["ssl_days_left"] = days_left
        if days_left < 7:
            result["status"] = "urgent"; result["errors"].append(f"SSL expires in {days_left} days")
        elif days_left < 21:
            if result["status"] == "ok": result["status"] = "needs_review"
            result["errors"].append(f"SSL expires in {days_left} days")
    except Exception as e:
        result["errors"].append(f"SSL check failed: {str(e)}")

    # Domain registration expiry. A failure to LOOK IT UP is not a finding
    # (some registries don't publish RDAP data) - only a genuinely soon expiry is.
    result["domain_days_left"] = check_domain_expiry(hostname)
    if result["domain_days_left"] is not None:
        if result["domain_days_left"] < 14:
            result["status"] = "urgent"; result["errors"].append(f"Domain registration expires in {result['domain_days_left']} days")
        elif result["domain_days_left"] < 30:
            if result["status"] == "ok": result["status"] = "needs_review"
            result["errors"].append(f"Domain registration expires in {result['domain_days_left']} days")

    if html:
        broken = check_links(url, html)
        result["broken_links"] = broken
        if broken:
            if result["status"] == "ok": result["status"] = "needs_review"
            result["errors"].append(f"{len(broken)} broken link(s) found")

        form_info = check_forms(html, url)
        result["form_check"] = form_info
        if not form_info["found"]:
            if result["status"] == "ok": result["status"] = "needs_review"
            result["errors"].append("No <form> tag detected on homepage")
        for form_issue in form_info["issues"]:
            if result["status"] == "ok": result["status"] = "needs_review"
            result["errors"].append(form_issue)

    return result

def main():
    with open('clients.yaml') as f:
        data = yaml.safe_load(f)
    results = [check_site(c) for c in data['clients']]

    heartbeat_url = (data.get('business') or {}).get('heartbeat_url')
    if heartbeat_url:
        ping_heartbeat(heartbeat_url)

    with open('logs/latest.json', 'w') as f:
        json.dump(results, f, indent=2)

    date_str = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    import os
    os.makedirs('logs/history', exist_ok=True)
    with open(f'logs/history/{date_str}.json', 'w') as f:
        json.dump(results, f, indent=2)

    print(json.dumps(results, indent=2))

if __name__ == "__main__":
    main()

