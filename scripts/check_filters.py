"""
Shared filters for site-check data.

Exists because the same question - "is this flagged link actually broken for a
human visitor?" - is asked in two places (the checker that writes logs, and the
report generator that reads 30 days of history back out). Two copies of that
rule would drift apart, and a rule that drifts means a client gets told about a
problem that does not exist. One module, both callers.
"""

from urllib.parse import urlparse

# Cloudflare rewrites visible email addresses on a page into links to
# /cdn-cgi/l/email-protection#<hex>. Those URLs decode in a real browser and
# 404 to anything else, so they are NOT broken links - they are bot protection
# working as designed. Flagging them caused a false "2 broken links" alert on
# KCM Cleaning every single day from 31 July 2026, which then repeated in every
# monthly report draft. Any path under /cdn-cgi/ is Cloudflare internals and is
# never a genuine on-page link a visitor can click.
IGNORABLE_PATH_PREFIXES = (
    "/cdn-cgi/",
)


def is_ignorable_link(url):
    """True for links that legitimately fail automated checks by design.

    These are never reported as broken. Keep this list short and specific:
    every entry is a blind spot in link monitoring, so it needs a reason that
    would convince the client if they asked why a 404 was not flagged.
    """
    try:
        path = urlparse(url).path or ""
    except ValueError:
        return False
    return path.startswith(IGNORABLE_PATH_PREFIXES)


def broken_links_all_ignorable(record):
    """True if every broken link recorded in a site-check record is ignorable.

    Used when reading history: a record from before the checker learned about
    /cdn-cgi/ links should not count against a client in a later report.
    """
    broken = record.get("broken_links") or []
    if not broken:
        return False
    for link in broken:
        url = link.get("url") if isinstance(link, dict) else str(link)
        if not is_ignorable_link(url):
            return False
    return True
