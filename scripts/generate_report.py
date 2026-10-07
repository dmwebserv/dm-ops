import json
import os
import sys
import glob
import yaml
import requests
from datetime import datetime, timezone, timedelta
from qc_review import qc_review
from anthropic_client import call_claude
from content_guard import find_action_promises
from check_filters import broken_links_all_ignorable

ANTHROPIC_API_KEY = os.environ["ANTHROPIC_API_KEY"]
DAYS_BACK = 30

def load_history_for_client(client_id, days_back=DAYS_BACK):
    cutoff = datetime.now(timezone.utc) - timedelta(days=days_back)
    records = []
    for path in sorted(glob.glob("logs/history/*.json")):
        date_str = os.path.basename(path).replace(".json", "")
        # Two filename generations: date-only (one run a day, before the
        # twice-daily schedule) and date-time (current). Both are read; a file
        # neither parser recognises is skipped rather than crashing the rollup.
        file_date = None
        for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H-%M"):
            try:
                file_date = datetime.strptime(date_str, fmt).replace(tzinfo=timezone.utc)
                break
            except ValueError:
                continue
        if file_date is None or file_date < cutoff:
            continue
        with open(path) as f:
            day_results = json.load(f)
        for r in day_results:
            if r["id"] == client_id:
                records.append(r)
    return records

def load_analytics(client_id):
    """Latest visitor figures for a client, from the archived daily snapshots.

    Returns None when there is genuinely nothing to say - no site_tag yet, no
    snapshots, or too little data to be meaningful. The rule that matters: a
    client with analytics simply not wired up must NEVER be shown as "0
    visitors", because that is a lie about their traffic. Absent, or a plain
    statement that counting has just started, are the only honest options.

    Monthly comparison works on the rolling 30-day windows the snapshots carry:
    the newest snapshot vs the oldest one that is at least ~25 days older. No
    old snapshot means no comparison is offered (never an invented one).
    """
    snapshots = []
    for path in sorted(glob.glob("logs/analytics/history/*.json")):
        name = os.path.basename(path).replace(".json", "")
        try:
            when = datetime.strptime(name, "%Y-%m-%dT%H-%M").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        snapshots.append((when, path))
    if not snapshots:
        return None

    def entry_at(path):
        try:
            for row in json.load(open(path)):
                if row.get("id") == client_id:
                    return row
        except (json.JSONDecodeError, OSError):
            return None
        return None

    latest_when, latest_path = snapshots[-1]
    latest = entry_at(latest_path)
    if not latest or not latest.get("pageviews"):
        return None
    if (latest.get("coverage_days") or 0) < 5:
        # A couple of days of data would undersell a quiet site and invite
        # false conclusions in a client email. Wait until it means something.
        return None

    summary = {
        "pageviews": latest.get("pageviews"),
        "visits": latest.get("visits"),
        "enquiries": latest.get("enquiries"),
        "top_pages": latest.get("top_pages") or [],
        "top_sources": latest.get("top_sources") or [],
        "devices": latest.get("devices") or {},
        "coverage_days": latest.get("coverage_days"),
        "window_days": DAYS_BACK,
    }

    # Month-on-month, only when a genuinely older snapshot exists.
    older = [(w, p) for (w, p) in snapshots if (latest_when - w).days >= 25]
    if older:
        prev = entry_at(older[-1][1])
        if prev and prev.get("pageviews"):
            summary["previous_pageviews"] = prev["pageviews"]
            summary["change_pct"] = round(
                (summary["pageviews"] - prev["pageviews"]) / prev["pageviews"] * 100
            )
    else:
        summary["first_period"] = True

    return summary


def load_search_console(client_id):
    """Search performance for a client, from the weekly Search Console pull.

    Returns None when there is genuinely nothing to say - no property shared
    yet, no snapshots, or a window with no impressions at all (a site nobody
    is finding is NOT the same as a site with "0 clicks", and for a business
    owner the two read very differently). Absent is the only honest option
    until the data can carry a sentence.

    Shape mirrors load_analytics(): everything the prompt may cite, or None.
    """
    path = "logs/search-console/latest.json"
    if not os.path.exists(path):
        return None
    try:
        rows = json.load(open(path))
    except (json.JSONDecodeError, OSError):
        return None
    row = next((r for r in rows if r.get("id") == client_id), None)
    if not row or row.get("clicks") is None or not row.get("impressions"):
        return None
    return {
        "clicks": row["clicks"],
        "impressions": row["impressions"],
        "ctr": row.get("ctr"),
        "position": row.get("position"),
        "top_queries": row.get("top_queries") or [],
        "coverage_days": row.get("coverage_days"),
    }


def load_reviews(client_id):
    """Current Google rating and review count, or None when there is nothing
    real to say. Absent, never zero - the same rule as every other section."""
    path = "logs/reviews/latest.json"
    if not os.path.exists(path):
        return None
    try:
        rows = json.load(open(path))
    except (json.JSONDecodeError, OSError):
        return None
    row = next((r for r in rows if r.get("id") == client_id), None)
    if not row or (row.get("rating") is None and row.get("review_count") is None):
        return None
    return {"rating": row.get("rating"), "review_count": row.get("review_count")}


def summarise(records):
    if not records:
        return None
    total = len(records)
    # Uptime = site was reachable and didn't 5xx. Broken links / SSL warnings /
    # missing-form flags are real issues but NOT downtime, so they must not
    # count against uptime.
    up_count = sum(
        1 for r in records
        if not any("unreachable" in e or "Server error" in e for e in r.get("errors", []))
    )
    uptime_pct = round((up_count / total) * 100, 1)

    response_times = [r["response_time_ms"] for r in records if r.get("response_time_ms")]
    avg_response = round(sum(response_times) / len(response_times)) if response_times else None

    all_errors = []
    for r in records:
        # History still holds records from before the checker learned to ignore
        # Cloudflare /cdn-cgi/ links (see check_filters.py). Those records say
        # "N broken link(s) found" about a problem that never existed, so they
        # are filtered out here rather than repeating in another report.
        legacy_false_positive = broken_links_all_ignorable(r)
        for e in r.get("errors", []):
            if legacy_false_positive and "broken link" in e:
                continue
            all_errors.append({"date": r["checked_at"][:10], "issue": e})

    ssl_values = [r["ssl_days_left"] for r in records if r.get("ssl_days_left") is not None]
    ssl_latest = ssl_values[-1] if ssl_values else None

    # Older records predate the domain-expiry check, so this is absent from
    # most history - .get() keeps the rollup working across the changeover.
    domain_values = [r["domain_days_left"] for r in records if r.get("domain_days_left") is not None]
    domain_latest = domain_values[-1] if domain_values else None

    # Per-day uptime, for the strip in the email. Bucketed by day because runs
    # are twice-daily and one block per day tells the real story (two blocks a
    # day would just be noise). Same downtime definition as the headline figure:
    # reachable and no server error.
    by_day = {}
    for r in records:
        day = r["checked_at"][:10]
        bucket = by_day.setdefault(day, {"total": 0, "up": 0})
        bucket["total"] += 1
        if not any("unreachable" in e or "Server error" in e for e in r.get("errors", [])):
            bucket["up"] += 1
    daily_uptime = [
        {"date": day, "pct": round(b["up"] / b["total"] * 100, 1)}
        for day, b in sorted(by_day.items()) if b["total"]
    ]

    return {
        "checks_run": total,
        "uptime_pct": uptime_pct,
        "avg_response_ms": avg_response,
        "issues": all_errors,
        "ssl_days_left_latest": ssl_latest,
        "domain_days_left_latest": domain_latest,
        "daily_uptime": daily_uptime,
    }

def needs_human_review(summary):
    """Decide whether this report should be held for manual review instead of
    auto-sent. Default is to auto-send; only hold when something is genuinely
    unusual, since that's when a second pair of eyes actually adds value."""
    reasons = []
    if summary["checks_run"] < 7:
        reasons.append(f"only {summary['checks_run']} day(s) of data this period (thin sample)")
    if summary["uptime_pct"] < 99.0:
        reasons.append(f"uptime dropped to {summary['uptime_pct']}%")
    if summary["ssl_days_left_latest"] is not None and summary["ssl_days_left_latest"] < 14:
        reasons.append(f"SSL expires in {summary['ssl_days_left_latest']} days (urgent)")
    if len(summary["issues"]) >= 3:
        reasons.append(f"{len(summary['issues'])} issues flagged this period (higher than usual)")
    return reasons

def draft_report(client_name, contact_name, sender_name, summary, period_label, model):
    if summary["issues"]:
        issues_text = "\n".join(f"- {i['date']}: {i['issue']}" for i in summary["issues"])
    else:
        issues_text = "None recorded this period."

    # Only offered to the draft when the data exists (it is absent from
    # history recorded before the check shipped) - the prompt must never see
    # a figure the report cannot actually cite.
    domain_line = ""
    if summary.get("domain_days_left_latest") is not None:
        domain_line = f"- Domain registration valid for: {summary['domain_days_left_latest']} more days\n"

    # Visitor block, built only from analytics figures that actually exist.
    a = summary.get("analytics")
    visitors_block = ""
    visitors_rules = ""
    if a:
        lines = []
        if a.get("visits") is not None:
            lines.append(f"- Visits: {a['visits']}")
        lines.append(f"- Page views: {a['pageviews']}")
        if a.get("enquiries") is not None:
            lines.append(f"- Enquiries received through the website form: {a['enquiries']}")
        if a.get("top_pages"):
            tops = ", ".join(f"{p['path']} ({p['views']} views)" for p in a["top_pages"][:4])
            lines.append(f"- Most-viewed pages: {tops}")
        if a.get("top_sources"):
            srcs = ", ".join(f"{s['source']} ({s['views']})" for s in a["top_sources"][:4])
            lines.append(f"- Where visitors came from: {srcs}")
        if a.get("devices"):
            total = sum(a["devices"].values()) or 1
            mob = a["devices"].get("mobile", 0)
            lines.append(f"- Devices: about {round(mob / total * 100)}% mobile, "
                         f"{round(a['devices'].get('desktop', 0) / total * 100)}% desktop")
        if a.get("change_pct") is not None:
            direction = "up" if a["change_pct"] >= 0 else "down"
            lines.append(f"- Compared with the previous 30 days: {direction} {abs(a['change_pct'])}% in page views")
        visitors_block = (
            "\nVisitor data (from cookieless analytics, collected automatically - these are real people, bots filtered out):\n"
            + "\n".join(lines) + "\n"
        )
        visitors_rules = (
            "\n- The visitor numbers cover the last " + str(a.get("window_days", 30)) + " days and are grounded in the data above. "
            "Include ONE short paragraph about visitors (roughly 2-3 sentences): the headline number, anything genuinely interesting "
            "in the pages or sources, and the enquiry figure if it is there. Give it the heading \"Your visitors\". "
            "Write it for a business owner, not an analyst.\n"
            "- If the page-view figure and the visit figure are both given, prefer \"visits\" for the headline number and use "
            "page views only if visits are absent.\n"
        )
        if a.get("first_period"):
            visitors_rules += (
                "- This is the first period with visitor data, so there is nothing to compare against yet. Say plainly that "
                "this month is the starting point and that next month's update will show how it has changed.\n"
            )
        if (a.get("coverage_days") or 30) < 25:
            visitors_rules += (
                f"- Counting only started part-way through this period ({a.get('coverage_days')} days of data). Say that plainly - "
                "do not present it as a full month's traffic.\n"
            )

    # Search Console - what people typed to find the site. Folded into the
    # visitor paragraph rather than given its own heading: to a business owner
    # "how they found you" and "that they found you" are one story.
    rv = summary.get("reviews")
    if rv:
        bits = []
        if rv.get("rating") is not None:
            bits.append(f"- Current Google rating: {rv['rating']} out of 5")
        if rv.get("review_count") is not None:
            bits.append(f"- Number of Google reviews: {rv['review_count']}")
        if bits:
            visitors_block += "\nGoogle reviews:\n" + "\n".join(bits) + "\n"
            visitors_rules += (
                "- If you mention the Google rating, state it as a fact in a few words (for example "
                "\"you are on 4.9 stars from 23 reviews\"). Do not advise the client to seek more reviews, "
                "do not suggest anything is being done about them, and never invent a number.\n"
            )

    sc = summary.get("search")
    if sc:
        lines = [
            f"- Times the site appeared in Google search results: {sc['impressions']}",
            f"- People who clicked through from Google: {sc['clicks']}",
        ]
        if sc.get("position") is not None:
            lines.append(f"- Average position in the results: {sc['position']}")
        if sc.get("top_queries"):
            tops = ", ".join(f"\"{q['query']}\" ({q['clicks']} clicks)" for q in sc["top_queries"][:3])
            lines.append(f"- What people searched to find the site: {tops}")
        visitors_block += (
            "\nSearch data (from Google Search Console, over the last "
            + str(sc.get("coverage_days") or 28) + " days):\n" + "\n".join(lines) + "\n"
        )
        visitors_rules += (
            "- The search figures are separate from the visitor figures: they count appearances in Google results "
            "and clicks from those results. Do not add them to or confuse them with visits.\n"
            "- If you use the search figures, keep it to one natural sentence (e.g. what people searched for, or how "
            "often the site appeared). Do not quote the average position unless it is under 10 - a position of 20 "
            "sounds gloomy without context and is not worth raising unless the client asks.\n"
        )

    prompt = f"""You are writing a short monthly update to a small business client about their website, on behalf of {sender_name}, a freelance web designer. The client is a busy tradesperson or small business owner: not technical, not interested in a system report, and probably reading this on their phone. Write the way you would talk to them on the phone - warm, plain, direct, human. Contractions are fine. Short sentences. "I checked your site thirty times this month" beats "the system ran 30 automated checks".

This is a one-way informational update, not a conversation - do not ask the client questions or invite them to choose between options; state what will happen next as a plain fact.

Greet the client as "{contact_name}" and sign off as "{sender_name}". Do not use placeholder text like "Hi there" or "[Your name]" - use the real names given. Use standard hyphens (-) only, never em dashes or en dashes.

Client business: {client_name}
Contact: {contact_name}
Sent by: {sender_name}
Period: {period_label}

Data:
- Automated checks run: {summary['checks_run']}
- Uptime: {summary['uptime_pct']}%
- Average page load response time: {summary['avg_response_ms']}ms
- SSL certificate valid for: {summary['ssl_days_left_latest']} more days
{domain_line}- Issues detected during this period:
{issues_text}
{visitors_block}
Shape it like this:
- Open with the most useful sentence of the month - usually uptime and what it means for them - not with a description of the checking system.
- Then three or four short sections under plain, spoken headings (think "How your site did", "Anything worth knowing", "What's next"). Use your judgement over those exact words, and skip any section with nothing real to say rather than filling space.
- If there were no issues, say so plainly and warmly without over-claiming.
- Close with one genuine sentence, then sign off.

Keep it tight: 150-220 words (a little more when there is visitor data).

Critical accuracy rules, these override tone:
- The data above is automated monitoring only. It records what was DETECTED. It contains no record of any repair work.
- Therefore never promise or imply that any work will happen, is happening, or has happened. Banned phrasing includes "will be fixed", "will be handled", "will be sorted", "being renewed", "taken care of", "ahead of expiry", and anything similar. The only permitted status wording is that something "has been flagged" or "is being looked into".
- Never promise a specific future date, deadline, or completion time.
- Never state a calendar date that is not given above. If told a number of days, say the number of days, do not convert it into a month or date.
- Do not invent any figure not given above.
- No marketing language, no filler ("we're pleased to report"), and no corporate words like "leverage", "utilise" or "solutions".{visitors_rules}"""

    return call_claude(ANTHROPIC_API_KEY, model, prompt, 600)

def _uptime_strip_html(summary):
    """A thin per-day uptime strip: one block per day the site was checked.

    A table of coloured cells rather than a drawn sparkline, because email
    clients strip SVGs and block remote images but they all render a background
    colour on a table cell. Rendered only with 5+ days of data - a two-block
    strip is a worse answer than none, same principle as the visitor section.

    Colour is uptime only: green means every check passed that day, amber means
    some passed and some did not, red means the site was unreachable all day.
    Anything not green is therefore a flagged day, and the caption says so
    without claiming the body below mentions it.
    """
    daily = summary.get("daily_uptime") or []
    if len(daily) < 5:
        return ""

    cells = []
    flagged = False
    width = round(100 / len(daily), 2)
    for i, d in enumerate(daily):
        pct = d.get("pct") or 0
        if pct >= 100:
            colour = "#c9d2cc"   # brand sage: every check passed
        elif pct > 0:
            colour = "#e0b055"   # some checks failed
            flagged = True
        else:
            colour = "#c0574f"   # unreachable all day
            flagged = True
        # The gap between blocks is a right border, not spacer cells - half the
        # markup, and nothing for a client to collapse.
        border = "" if i == len(daily) - 1 else "border-right:2px solid #ffffff;"
        cells.append(
            f'<td width="{width}%" style="background-color:{colour}; height:20px; '
            f'line-height:20px; font-size:0; {border}">&nbsp;</td>'
        )

    legend = "Green means every check passed."
    if flagged:
        legend += " The other colours are days with something flagged."

    return f"""
          <tr>
            <td style="padding:6px 32px 8px 32px;">
              <div style="color:#888888; font-size:11px; text-transform:uppercase; letter-spacing:0.04em; margin-bottom:6px;">Day by day - {len(daily)} days checked</div>
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;">
                <tr>{''.join(cells)}</tr>
              </table>
              <div style="color:#999999; font-size:12px; line-height:1.5; margin-top:6px;">Each block is one day. {legend}</div>
            </td>
          </tr>"""


def render_email_html(body_markdown, client_name, period_label, summary):
    import markdown as md
    content_html = md.markdown(body_markdown, extensions=["nl2br"])

    ssl_display = f"{summary['ssl_days_left_latest']}d" if summary['ssl_days_left_latest'] is not None else "-"
    speed_display = f"{summary['avg_response_ms']}ms" if summary['avg_response_ms'] is not None else "-"

    # Client logo in the email header, loaded from the client's own site over
    # https. Email clients block data URIs and do not reliably render attached
    # images inline, so a hosted URL is the only dependable approach - and each
    # client's site is already serving its own logo. Missing URL or a blocked
    # image degrades to just the name, which is perfectly fine.
    logo_url = (summary.get("logo_url") or "").strip()
    logo_cell = ""
    if logo_url:
        logo_cell = (
            '<td style="vertical-align:middle; padding-right:12px;">'
            f'<img src="{logo_url}" width="42" height="42" alt="" '
            'style="display:block; width:42px; height:42px; border-radius:8px;">'
            '</td>'
        )

    # Second stat strip, visitors - only rendered when there are real figures.
    # No visitor row on a report that has no analytics: an empty or zeroed strip
    # would tell the client something false about their traffic.
    a = summary.get("analytics")
    visitors_row = ""
    if a:
        cells = []
        if a.get("visits") is not None:
            cells.append((a["visits"], "Visits"))
        cells.append((a["pageviews"], "Page Views"))
        if a.get("enquiries") is not None:
            cells.append((a["enquiries"], "Enquiries"))
        cell_html = ""
        for i, (value, label) in enumerate(cells):
            if i:
                cell_html += '<td width="4%"></td>'
            cell_html += (
                '<td width="{}%" align="center" style="background-color:#f9f9f9; border-radius:6px; padding:14px 8px;">'
                '<div style="color:#101513; font-size:20px; font-weight:700;">{}</div>'
                '<div style="color:#888888; font-size:11px; text-transform:uppercase; letter-spacing:0.04em; margin-top:2px;">{}</div>'
                '</td>'.format(round(92 / len(cells)), value, label)
            )
        visitors_row = f"""
          <tr>
            <td style="padding:4px 32px 8px 32px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                <tr>{cell_html}</tr>
              </table>
            </td>
          </tr>"""

    uptime_strip = _uptime_strip_html(summary)

    return f"""\
<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="margin:0; padding:0; background-color:#f4f4f4; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#f4f4f4; padding:24px 0;">
    <tr>
      <td align="center">
        <table role="presentation" width="600" cellpadding="0" cellspacing="0" style="background-color:#ffffff; border-radius:8px; overflow:hidden; max-width:600px;">
          <tr>
            <td style="background-color:#101513; height:6px; line-height:6px; font-size:0;">&nbsp;</td>
          </tr>
          <tr>
            <td style="padding:28px 32px 8px 32px;">
              <div style="color:#888888; font-size:12px; text-transform:uppercase; letter-spacing:0.08em; margin-bottom:8px;">Website Health Update</div>
              <table role="presentation" cellpadding="0" cellspacing="0" style="border-collapse:collapse;">
                <tr>
                  {logo_cell}
                  <td style="vertical-align:middle;">
                    <div style="color:#101513; font-size:20px; font-weight:600;">{client_name}</div>
                    <div style="color:#888888; font-size:13px;">{period_label}</div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding:16px 32px 8px 32px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                <tr>
                  <td width="33%" align="center" style="background-color:#f9f9f9; border-radius:6px; padding:14px 8px;">
                    <div style="color:#101513; font-size:20px; font-weight:700;">{summary['uptime_pct']}%</div>
                    <div style="color:#888888; font-size:11px; text-transform:uppercase; letter-spacing:0.04em; margin-top:2px;">Uptime</div>
                  </td>
                  <td width="4%"></td>
                  <td width="33%" align="center" style="background-color:#f9f9f9; border-radius:6px; padding:14px 8px;">
                    <div style="color:#101513; font-size:20px; font-weight:700;">{speed_display}</div>
                    <div style="color:#888888; font-size:11px; text-transform:uppercase; letter-spacing:0.04em; margin-top:2px;">Avg Speed</div>
                  </td>
                  <td width="4%"></td>
                  <td width="33%" align="center" style="background-color:#f9f9f9; border-radius:6px; padding:14px 8px;">
                    <div style="color:#101513; font-size:20px; font-weight:700;">{ssl_display}</div>
                    <div style="color:#888888; font-size:11px; text-transform:uppercase; letter-spacing:0.04em; margin-top:2px;">SSL Left</div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>{visitors_row}{uptime_strip}
          <tr>
            <td style="padding:20px 32px 32px 32px; color:#1a1a1a; font-size:15px; line-height:1.6;">
              {content_html}
            </td>
          </tr>
          <tr>
            <td style="padding:18px 32px; background-color:#f9f9f9; color:#888888; font-size:12px; line-height:1.5; border-top:1px solid #eeeeee;">
              DM Web Services - dmwebservices.co.uk
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

def send_email(to_email, to_name, from_email, from_name, subject, body_markdown, client_name, period_label, summary, attachment_path=None):
    resend_key = os.environ.get("RESEND_API_KEY")
    if not resend_key:
        raise RuntimeError("RESEND_API_KEY not set - cannot auto-send.")

    html_body = render_email_html(body_markdown, client_name, period_label, summary)
    payload = {
        "from": f"{from_name} <{from_email}>",
        "to": [to_email],
        "subject": subject,
        "html": html_body,
    }
    if attachment_path and os.path.exists(attachment_path):
        import base64 as _b64
        with open(attachment_path, "rb") as f:
            payload["attachments"] = [{
                "filename": os.path.basename(attachment_path),
                "content": _b64.b64encode(f.read()).decode(),
            }]
    resp = requests.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {resend_key}", "Content-Type": "application/json"},
        json=payload,
    )
    resp.raise_for_status()
    return resp.json()

def main():
    with open("clients.yaml") as f:
        config = yaml.safe_load(f)
        clients = config["clients"]
        business = config.get("business", {})

    sender_name = business.get("sender_name", "Your web team")
    from_email = business.get("from_email", "")
    test_mode = business.get("test_mode", False)
    test_email = business.get("test_email", "")
    force_send_for_testing = business.get("force_send_for_testing", False)
    model = business.get("anthropic_model", "claude-sonnet-4-6")

    # force_send_for_testing exists so test mode shows you the real draft even
    # when QC or the anomaly checks would hold it back. It must never do that
    # on a live run: with test_mode false, one stale boolean in config would
    # silently switch off BOTH safety gates on emails that reach real clients.
    # So forcing only has meaning inside test mode - outside it, the flag is
    # ignored with a loud warning rather than trusted. Flip test_mode, and
    # every gate applies again, regardless of what force is set to.
    if force_send_for_testing and not test_mode:
        print("WARNING: force_send_for_testing is set but test_mode is false - ignoring it. Live sends always respect QC and anomaly holds. Remove the flag from clients.yaml to silence this.")
        force_send_for_testing = False

    period_label = datetime.now(timezone.utc).strftime("%B %Y")
    month_str = datetime.now(timezone.utc).strftime("%Y-%m")

    os.makedirs("reports", exist_ok=True)
    os.makedirs("reports/_review_queue", exist_ok=True)

    send_failures = []

    for client in clients:
        if not client.get("care_plan"):
            continue

        contact_name = client.get("contact_name") or client["name"]
        contact_email = client.get("contact_email")

        records = load_history_for_client(client["id"])
        summary = summarise(records)

        if not summary:
            print(f"No data yet for {client['name']} - skipping.")
            continue

        # Visitor figures ride along inside the same summary so the prompt,
        # the email template and the PDF all read from one place. None when
        # this client has no meaningful analytics yet - see load_analytics().
        summary["analytics"] = load_analytics(client["id"])
        summary["search"] = load_search_console(client["id"])
        summary["reviews"] = load_reviews(client["id"])
        summary["logo_url"] = client.get("logo_url") or ""
        if summary["analytics"]:
            a = summary["analytics"]
            print(f"Analytics for {client['name']}: {a['pageviews']} page views over {a['coverage_days']} days"
                  + (f", {a['enquiries']} enquiries" if a.get("enquiries") is not None else "")
                  + (" (first period - no comparison yet)" if a.get("first_period") else ""))
        else:
            print(f"No visitor data for {client['name']} yet (no site_tag or too little data) - report continues without it.")

        report_text = draft_report(client["name"], contact_name, sender_name, summary, period_label, model)
        hold_reasons = [] if force_send_for_testing else needs_human_review(summary)

        full_doc = (
            f"# {client['name']} - Website Health Update ({period_label})\n\n"
            f"{report_text}\n\n---\n"
            f"*Raw data: {summary['checks_run']} automated check{'s' if summary['checks_run'] != 1 else ''}, "
            f"{summary['uptime_pct']}% uptime, {len(summary['issues'])} issue{'s' if len(summary['issues']) != 1 else ''} logged.*\n"
        )

        # Two independent checks on the written draft, on top of the
        # data-anomaly holds above:
        #   1. content_guard - a deterministic phrase scan. Cannot hallucinate,
        #      never varies between runs, costs nothing. Catches the promise
        #      phrasing that keeps leaking into drafts despite the prompt rules
        #      (see content_guard.py for the history).
        #   2. qc_review - a separate Claude call, genuinely skeptical but
        #      probabilistic (KNOWLEDGE.md documents its misses).
        # Both always run so the finding lands in the logs either way; only let
        # them BLOCK sending outside of test mode, so force_send_for_testing
        # still shows you the real draft even if a check has a concern about it.
        guard_findings = find_action_promises(report_text)
        if guard_findings:
            print(f"Draft guard flagged {client['name']}: {guard_findings}")

        qc_result = {"passed": True, "issues": []}
        if not hold_reasons:
            qc_result = qc_review(
                draft_text=report_text,
                source_facts={
                    **summary,
                    "reporting_period": period_label,
                    "client_name": client["name"],
                    "contact_name": contact_name,
                    "sender_name": sender_name,
                },
                contact_name=contact_name,
                sender_name=sender_name,
                model=model,
            )
            if not qc_result["passed"]:
                print(f"QC flagged issues for {client['name']}: {qc_result['issues']}")

        if not force_send_for_testing:
            hold_reasons.extend(f"Draft promises or implies work: {f}" for f in guard_findings)
            if not qc_result["passed"]:
                hold_reasons.extend(f"QC check failed: {issue}" for issue in qc_result["issues"])

        client_dir = f"reports/{client['id']}"
        os.makedirs(client_dir, exist_ok=True)
        out_path = f"{client_dir}/{month_str}.md"
        with open(out_path, "w") as f:
            f.write(full_doc)

        # Branded PDF alongside the markdown, attached to the email. Purely a
        # bonus: if anything about it fails, the report still sends (the
        # try/except keeps a PDF problem from ever blocking a client email).
        pdf_path = None
        try:
            from generate_pdf import build_report_pdf
            pdf_path = f"{client_dir}/{month_str}.pdf"
            build_report_pdf(client["name"], period_label, full_doc, summary, pdf_path, client_id=client["id"])
        except Exception as e:
            print(f"PDF generation failed for {client['name']} (sending email without it): {e}")
            pdf_path = None

        if hold_reasons:
            flag_path = f"reports/_review_queue/{client['id']}-{month_str}.md"
            with open(flag_path, "w") as f:
                f.write(f"HOLD FOR REVIEW - reasons:\n" + "\n".join(f"- {r}" for r in hold_reasons))
                f.write(f"\n\nTo: {contact_email}\n\n{full_doc}")
            print(f"HELD for review ({', '.join(hold_reasons)}): {flag_path}")
            continue

        send_to = test_email if test_mode else contact_email
        subject_prefix = "[TEST MODE] " if test_mode else ""

        if not send_to:
            print(f"No email address available for {client['name']} - cannot auto-send, holding.")
            continue

        # One client's send failing must not stop the others. Reports for the
        # remaining clients still get written and committed; the script exits
        # non-zero at the end so the failed send is visible in the run status.
        try:
            send_email(
                to_email=send_to,
                to_name=contact_name,
                from_email=from_email,
                from_name=sender_name,
                subject=f"{subject_prefix}{client['name']} - Website Health Update ({period_label})",
                body_markdown=full_doc,
                client_name=client["name"],
                period_label=period_label,
                summary=summary,
                attachment_path=pdf_path,
            )
            print(f"{'TEST-sent' if test_mode else 'Auto-sent'} to {send_to}: {out_path}")
        except Exception as e:
            send_failures.append(client["id"])
            print(f"ERROR: send failed for {client['name']} ({contact_email}): {e}")

    if send_failures:
        print(f"Finished with {len(send_failures)} send failure(s): {', '.join(send_failures)} - reports were still written and will be committed.")
        sys.exit(1)

if __name__ == "__main__":
    main()
