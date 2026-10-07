# DM Ops - Operating Guide

This is the guide for running the automation in this repo when you've lost all context -
six months from now, after a break, or handing it to someone else. It tells you what runs,
what it produces, what to do when something breaks, and what its real limits are.

For brand standards, business context, and technical conventions (how config is
structured, writing style rules, lessons learned from past bugs), see `KNOWLEDGE.md` -
this guide doesn't repeat that, it links to it.

## The ten systems

All of these are GitHub Actions workflows in `.github/workflows/`, runnable on their
schedule or manually via **Actions tab -> select workflow -> Run workflow**.

| Workflow file | Runs | What it does | What it produces |
|---|---|---|---|
| `site-checks.yml` | Twice daily, 8am and 6pm UTC | Checks each client site: uptime, SSL expiry, **domain registration expiry (RDAP)**, broken links (homepage first 30, minus links that legitimately fail automated checks - see `check_filters.py`; **plus a sitemap-driven inner-page crawl**: up to 8 pages x 15 links each), response time, and a **depth check on the enquiry form** (endpoint reachable over HTTPS, success page returns 200, `_honey` spam field present - it never submits anything). Transient fetch failures are retried before anything is declared unreachable. Maintains ONE rolling GitHub Issue: opened when something is flagged, updated only when the problem set changes (silence = nothing new), closed automatically when everything passes again. Pings `business.heartbeat_url` at the end when configured. | `logs/latest.json`, `logs/history/YYYY-MM-DDTHH-MM.json`, the rolling issue |
| `analytics.yml` | Daily, 9am UTC | Pulls cookieless visitor figures from Cloudflare Web Analytics into the repo: page views, top pages, referrers, devices, and enquiries (page views of the form's success page). Runs daily because Cloudflare's free RUM dataset keeps only a ~30-day window - a month archived here is a month the API could not otherwise show again. Needs `business.cloudflare_account_id` in clients.yaml and the `CLOUDFLARE_API_TOKEN` secret. | `logs/analytics/latest.json`, `logs/analytics/history/YYYY-MM-DDTHH-MM.json` |
| `seo-checks.yml` | Weekly, Monday 8am UTC | Scans each client's homepage for on-page SEO signals: title tag, meta description, H1 structure, image alt text, Open Graph tags, viewport meta, robots.txt/sitemap.xml presence, word count. Also runs a **Google PageSpeed Insights check** (mobile): performance score, Core Web Vitals (LCP, CLS, TBT) and page weight - needs `business.pagespeed_api_key`; without it that part is skipped with a note. | `logs/seo/latest.json`, `logs/seo/history/YYYY-MM-DD.json` |
| `growth-report.yml` | Monthly, 1st at 9am UTC | Reads the latest SEO findings, asks Claude to pick the top 3 highest-impact actions per client in plain English. Always held for review (doubles as sales/upsell material). | `reports/{client_id}/growth-YYYY-MM.md`, `reports/_review_queue/{client_id}-growth-YYYY-MM.md` |
| `monthly-report.yml` | Monthly, 1st at 9am UTC | Reads the last 30 days of site-check history, calculates real numbers (uptime %, avg response time, SSL + domain days left, issues), drafts a plain-English health update, then runs two independent checks on the draft: a deterministic promise guard (`content_guard.py`, fails closed on any "will be fixed"-style phrasing) and the QC pass. Builds a branded PDF of the same report (`generate_pdf.py` - the email still sends without it if PDF generation fails). Emails it (via Resend, PDF attached) only if nothing is anomalous and both checks pass; otherwise holds it for review. One client's failure cannot block another's report. | `reports/{client_id}/YYYY-MM.md`, `reports/{client_id}/YYYY-MM.pdf`, sometimes `reports/_review_queue/{client_id}-YYYY-MM.md`, an outbound email |
| `social-drafts.yml` | Monthly, 1st at 9am UTC | Fetches each client's own homepage, drafts 3 social post captions grounded in real site content. Always held for review (needs a human pass + real photos before posting - never auto-posted anywhere). | `reports/{client_id}/social-YYYY-MM.md`, `reports/_review_queue/{client_id}-social-YYYY-MM.md` |
| `competitor-intel.yml` | Monthly, 1st at 6am UTC (ahead of the 9am reports) | Competitors belong to DM Web Services, not to individual clients. If `business.competitors` is configured in `clients.yaml`, fetches each competitor URL, diffs against the last snapshot, and - only for genuine detected changes - drafts a single internal briefing about DM Web Services' own market. Does nothing at all if no competitors are configured. | `logs/competitors/history/YYYY-MM-DD/*.txt`, `logs/competitors/latest.json`, `reports/_business/competitors-YYYY-MM.md`, `reports/_review_queue/business-competitors-YYYY-MM.md` (only when something changed) |
| `search-console.yml` | Weekly, Monday 6:30am UTC | Search performance (clicks, impressions, average position, top queries and pages) for clients with a `search_console.property` set in clients.yaml. Weekly, not daily: Search Console keeps 16 months of history, so nothing is lost by pulling slowly. Auth is a Google service account shared on each property; the key lives in the `GSC_SERVICE_ACCOUNT_JSON` secret. See `docs/SEARCH-CONSOLE-SETUP.md`. | `logs/search-console/history/<timestamp>.json`, `logs/search-console/latest.json` |
| `reviews.yml` | Weekly, Monday 6:45am UTC | Google rating and review count per client via the Places API (New) - see `docs/GOOGLE-BUSINESS-PROFILE.md`. Place IDs are resolved by text search from name + area unless pinned in `clients.yaml`; several matching listings are reported rather than guessed between. Needs the `GOOGLE_PLACES_API_KEY` secret; absent, it logs "nothing to fetch" and exits 0. | `logs/reviews/history/<timestamp>.json`, `logs/reviews/latest.json` |
| `refresh-dashboard.yml` | Manual only (Actions -> Refresh dashboard -> Run workflow) | One tap: runs the site checks, the Cloudflare pull, Search Console and reviews, commits the fresh data, rebuilds the dashboard, and republishes it. Deliberately excludes the SEO/PageSpeed scan and competitor intel. See `docs/DASHBOARD.md`. | `logs/` (fresh data), `dashboard/`, plus a published page when Pages is configured |
| `dashboard.yml` | Weekly, Monday 7am UTC | Rebuilds a single-page console (see **docs/DASHBOARD.md** for how to view it - it is a private repo, so GitHub will not render the HTML for you): revenue, client health, uptime history, SEO findings, competitor watch, review queue, **traffic (visits/page views/enquiries per client, from the archived Cloudflare snapshots)**, and live pass/fail status of every workflow above (via the GitHub Actions API). | `dashboard/index.html`, `dashboard/data.json` |

Two more workflows are not part of the scheduled automation. `claude.yml` is issue-comment
automation, i.e. how this whole system gets built and fixed; it has no schedule and fires on
`issue_comment`, `pull_request_review_comment`, and `issues: opened/assigned`.
`refresh-dashboard.yml` is the manual one-tap refresh: it refetches the live data, rebuilds the
dashboard and republishes it, for when the weekly schedule is not soon enough (see
`docs/DASHBOARD.md`).

## Data flow: what writes where

**Inputs** (you edit these):
- `clients.yaml` - the only file you should routinely hand-edit. Client register, and
  business config (sender name, test mode, care plan pricing, `business.competitors` -
  see "How to add a competitor" below).

**Working data** (machine-written, safe to delete and let regenerate - except history, which
is cheap to keep and expensive to lose):
- `logs/latest.json`, `logs/history/YYYY-MM-DD.json` - site-check results. History is the
  input to `monthly-report.yml`'s 30-day rollup; losing recent history thins that data and
  can trigger a "thin sample" hold.
- `logs/seo/latest.json`, `logs/seo/history/YYYY-MM-DD.json` - SEO scan results.
- `logs/competitors/history/YYYY-MM-DD/{competitor-slug}.txt`,
  `logs/competitors/latest.json` - competitor page snapshots and the latest diff (business-
  level - one snapshot set for DM Web Services' own market, not per client). The most
  recent dated folder *before today* is what tomorrow's run diffs against - don't delete the
  most recent history folder or the next run will treat it as a fresh baseline.

**Outputs** (the actual deliverables):
- `reports/{client_id}/YYYY-MM.md`, `reports/{client_id}/growth-YYYY-MM.md`,
  `reports/{client_id}/social-YYYY-MM.md` - every per-client report ever generated, sent or
  held. This is the permanent archive. Nothing in this repo ever deletes from here
  automatically.
- `reports/_business/competitors-YYYY-MM.md` - the same permanent archive, but for the
  business-level competitor briefing (there's no client to file it under).
- Outbound emails via Resend (monthly health reports only - nothing else sends anywhere).

**Review queue** (transient, the one place designed to be cleared):
- `reports/_review_queue/{client_id}[-growth|-social]-YYYY-MM.md`,
  `reports/_review_queue/business-competitors-YYYY-MM.md` - copies of held reports, for you
  to read. See "Clear the review queue" below.

**Dashboard** (a read-only view built from everything above):
- `dashboard/index.html`, `dashboard/data.json` - rebuilt weekly from `clients.yaml`, all
  the `logs/` data, the review queue, and live GitHub Actions run status. Never a source of
  truth itself - if it looks wrong, check the underlying files, not the dashboard.

## Secrets and external services

| Secret / service | Used by | What breaks if it fails |
|---|---|---|
| `GOOGLE_PLACES_API_KEY` (GitHub secret) | `check_reviews.py` | A Places API (New) key, restricted to Places API (New) in the Cloud console, on a project with billing enabled. Absent: rating/review lines simply do not appear anywhere. Google errors are translated into the fix ("API not enabled", "key rejected", "quota exceeded") rather than failing silently. |
| `GSC_SERVICE_ACCOUNT_JSON` (GitHub secret) | `fetch_search_console.py` | Raw JSON or base64 of a Google service account key. Absent: the script logs "nothing to fetch" and exits 0, so the workflow is green and the report simply has no search section. A property not shared with the service account is noted per-client and does not fail the run. |
| `ANTHROPIC_API_KEY` (GitHub secret) | `generate_report.py`, `generate_growth_report.py`, `generate_social_drafts.py`, `generate_competitor_report.py`, `qc_review.py` (used by all four) | Any of these scripts fails immediately and loudly (uncaught API error) - no partial or garbled report is ever written, because the "commit" step in each workflow only runs if the drafting step succeeded. Worst case: that month's report/briefing simply doesn't get generated until the key is fixed and the workflow re-run (manually, via workflow_dispatch - it won't retry itself). The model ID itself (`business.anthropic_model` in `clients.yaml`) is a separate failure mode from the key - see Troubleshooting below. |
| `RESEND_API_KEY` (GitHub secret) | `generate_report.py` only, for the actual send | If this is bad, the email send raises and crashes `generate_report.py` - but this can happen *after* some clients in the loop were already drafted successfully in that run. Because the failure aborts the whole script, the commit step is skipped entirely, so **no client's report is committed that run**, not just the one that failed to send. Re-run once the key is fixed. |
| `CLOUDFLARE_API_TOKEN` (GitHub secret) | `fetch_analytics.py` (daily analytics pull) | Without it, no analytics are fetched and no `logs/analytics/` files are written - the monthly report simply has no visitor section (it never shows a false zero). Token needs Account > Web Analytics:Edit (to create sites via API) and Account Analytics:Read. Create at dash.cloudflare.com > My Profile > API Tokens. |
| Resend sending domain / IONOS DNS (SPF, DKIM, DMARC on `updates.dmwebservices.co.uk`) | Email deliverability | This is the one silent failure mode: if DNS records lapse or get misconfigured, Resend's API call can still succeed (200 OK) while the email itself gets spam-filtered or bounced at the recipient's end. Nothing in this system currently detects that - check Resend's own dashboard/logs periodically, don't rely on the workflow going green. |
| `GITHUB_TOKEN` (auto-provided by Actions, no setup needed) | Every workflow's commit/push step; `notify.py` (creates issues); `generate_dashboard.py` (reads Actions API for run status) | If repo Settings -> Actions -> General -> Workflow permissions isn't "Read and write", every commit step fails with exit code 128 (this is the #1 historical failure mode - see `KNOWLEDGE.md`). If `notify.py`'s issue-creation call fails, `site-checks.yml`'s commit step is also skipped that day (same all-or-nothing step behavior as above), so that day's check results don't get committed either. |
| GitHub Actions itself | All scheduling and compute | If Actions is down or disabled for the repo, nothing runs, nothing notifies you that nothing ran. This is what the **heartbeat** exists for: set `business.heartbeat_url` in `clients.yaml` to a [healthchecks.io](https://healthchecks.io) check URL (free tier), and `check_sites.py` pings it at the end of every successful run. If the pings stop, healthchecks.io emails you - the one failure no in-repo system can see. Until that URL is configured, the old limitation still applies: silence looks identical to everything being fine. |
| `business.pagespeed_api_key` (optional, not a secret file - lives in `clients.yaml`) | `seo_check.py` (weekly performance check) | With no key, the PageSpeed part is skipped quietly and the rest of the SEO scan runs normally. Get a free key: Google Cloud Console -> enable "PageSpeed Insights API" -> Credentials -> API key. A dedicated key is effectively required: the anonymous keyless quota is shared by every anonymous caller on the internet and returned HTTP 429 immediately in testing. |

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `growth-report.yml`, `monthly-report.yml`, `social-drafts.yml`, and/or `competitor-intel.yml` all fail at the drafting step, with an error that names a model | `business.anthropic_model` in `clients.yaml` has been retired, renamed, or was never a valid model ID - this looks exactly like a bad `ANTHROPIC_API_KEY` but isn't | The error is deliberately explicit about this (see `scripts/anthropic_client.py`) - it names the model and points here rather than leaving you to deduce it. Check Anthropic's current model list and update `business.anthropic_model` to a valid ID. No code change needed - every script reads it from config |

## How to add a client

**Preferred: the one-command way.**

```bash
python3 scripts/add_client.py --id acme --name "Acme Roofing" \
    --url https://acmeroofing.co.uk --contact "Jane" --email jane@acmeroofing.co.uk \
    --care-plan          # or --monitor-only for monitoring without reports
```

Run without flags and it prompts instead. It validates the whole file before writing
(leaving `clients.yaml.bak` behind), refuses duplicate ids, and then prints the onboarding
checklist: monitoring confirmation, analytics tag, Search Console, Business Profile, and
the first-report review steps. `--dry-run` shows the block without touching anything.

**Manual way** (equivalent - edit `clients.yaml`, add an entry under `clients:`):

```yaml
  - id: newclient
    name: New Client Ltd
    url: https://newclient.co.uk
    care_plan: true
    contact_name: "Their Name"
    contact_email: "their@email.com"
    notes: ""
```

Set `care_plan: false` to keep a client monitored (site checks, SEO scans) without ever
generating or sending reports for them.

After adding a client, the first **monthly report** includes a branded PDF
(`reports/{id}/YYYY-MM.pdf`) attached to the email - generated by `scripts/generate_pdf.py`
from the same drafted text, in DM Web Services' minimal brand style (Inter, the dm. mark,
#101513 accents). Regenerate any month's PDF by hand with:

```bash
python3 scripts/generate_pdf.py --client acme --month 2025-11    # or --all
```

## How to add a competitor

Competitors belong to DM Web Services, not to any individual client - this tracks who DM
Web Services competes with (other web design studios), not a client's own trade rivals.
Add to `business.competitors` in `clients.yaml`:

```yaml
business:
  ...
  competitors:
    - name: "Some Local Studio"
      url: "https://example.co.uk"
```

The first `competitor-intel.yml` run after adding one records a baseline only (no briefing).
The next run compares against it and drafts a single briefing - covering every competitor
that changed, not one per competitor - only if something commercially meaningful actually
changed. See "Known limits" below for what it can and can't see.

## How to clear the review queue

`reports/_review_queue/` has no automatic expiry - it only grows. Run
`scripts/clear_review_queue.py` yourself when you want to clear old items you've already
read:

```
python3 scripts/clear_review_queue.py --dry-run              # see what would go, default 60 days
python3 scripts/clear_review_queue.py --older-than 30         # actually delete anything older than 30 days
```

This only ever touches `reports/_review_queue/` - it never touches `reports/{client_id}/`,
which is the permanent archive. It's deliberately not wired into any scheduled workflow;
run it yourself when you've actually read what's in there.

## How to pause or stop things

- **Pause one workflow**: Actions tab -> select the workflow -> "..." -> Disable workflow.
  It won't run on schedule or show up for manual triggering until re-enabled.
- **Pause reporting for one client without stopping monitoring**: set `care_plan: false` in
  `clients.yaml`. Site checks and SEO scans keep running; no reports, emails, or social
  drafts get generated for them.
- **Stop monitoring a client entirely**: remove their entry from `clients.yaml`.
- **Stop everything at once**: disable all ten scheduled workflows individually (there's
  no single kill switch - each is a separate Actions toggle). `claude.yml` is unaffected by
  this since it's not on a schedule; disable it separately if you also want to stop `@claude`
  responding to issues/PRs.
- **Stop reports reaching real clients without disabling anything**: set `test_mode: true`
  in `clients.yaml`. This redirects every send to `test_email` and still runs everything
  else normally - the safest way to pause output without pausing the system.
- **`force_send_for_testing` only has any effect while `test_mode` is true.** It exists so
  test mode can show you the real draft even when a safety check would hold it back. On a
  live run it is now ignored (with a warning in the logs), so flipping `test_mode` off can
  never accidentally disable the anomaly holds or the QC/guard gates on emails that reach
  clients. Delete the flag from `clients.yaml` once you're live.

## Known limits

- **QC is a probabilistic second opinion, not a guarantee.** It meaningfully reduces the
  chance of a bad report reaching a client, but a QC pass is not proof a report is correct,
  and identical drafts can pass one run and fail the next. Full detail and a concrete
  example in `KNOWLEDGE.md`'s "QC layer notes" section. The deterministic `content_guard.py`
  phrase scan sits underneath it for the specific promise/"work will happen" failure class -
  it cannot miss, but it only covers that one class.
- **Analytics are cookieless and therefore approximate.** Cloudflare Web Analytics counts human page loads without cookies or client-side tracking IDs, so "visits" is a session estimate and repeat visits merge. That is the right trade for local business sites (no consent banner, privacy policy stays true); it is not a substitute for a full analytics suite. Bots are filtered out. The RUM dataset keeps roughly 30 days, which is why the daily pull archives everything - never query the API for a month you did not archive.
- **Enquiries are counted as page views of the success page** (`/thanks.html`), i.e. someone reached the "thanks" page after the form. That measures completed submissions, not attempted ones, and would miss an enquiry that failed before redirecting. The form depth check (site checks) covers the "form is broken" failure separately.
- **A client without analytics shows no visitor figures at all.** `load_analytics()` returns nothing until there is a site_tag AND at least 5 days of data, and the email/PDF omit the visitor strip entirely rather than showing zeros. Zeros on a real client report would be a false statement about their traffic.
- **The email speed figure is not real-user page load.** `response_time_ms` is measured
  from a GitHub Actions runner (a datacentre, not the client's visitors and not their
  region), and it is server response time, not full page load. Treat it as a directional
  health signal ("the server answers quickly"), not a Core Web Vitals substitute. The
  weekly PageSpeed check (lab data, mobile) is the better performance signal; real-user
  timing would need the analytics layer (RUM), which is on the roadmap.
- **The form check proves delivery is *possible*, not that it works.** It verifies the
  endpoint responds and the success page exists. It cannot prove that a submitted enquiry
  would actually arrive in the client's inbox - the only test for that is a real
  submission, which would put a test message in front of the client. Nothing here ever
  submits a form; that stays a deliberate manual decision (see "Form test submissions").
- **Domain expiry data depends on the registry.** It comes from RDAP (rdap.org, which
  redirects to the authoritative registry). All the current client domains (.co.uk,
  .com) publish it, but a registry that doesn't would simply show no data rather than a
  false warning - absence of a number is not a finding.
- **The inner-page crawl is capped, not exhaustive.** It walks up to 8 pages listed in
  the site's sitemap.xml and checks up to 15 links on each: the pages a sitemap names are
  the pages that matter, but a broken link deep inside a gallery page may still be
  missed. Increase `CRAWL_MAX_PAGES` / `CRAWL_MAX_LINKS_PER_PAGE` in `check_sites.py` if
  runtime allows. A site with no sitemap gets no crawl (the weekly SEO scan reports the
  missing sitemap separately).
- **Uptime figures now come from twice-daily samples.** The monthly report counts every
  run (roughly 60 a month rather than 30), so a site that breaks at lunchtime and is
  fixed by evening can no longer pass unnoticed as a perfect month - and equally, the
  percentage is aggregated from more, smaller samples, not a change in the site itself.
- **Site monitoring records detection, not repair.** `site-checks.yml` tells you a link is
  broken or SSL is expiring; nothing in this system fixes anything. Reports are written to
  never imply otherwise (they say an issue "has been flagged", never that it's "resolved").
- **Competitor tracking only sees public page text, fetched without a browser.** It's a
  plain HTTP GET plus HTML stripping - no JavaScript execution, so content rendered
  client-side (many modern SPA-style sites) won't be seen at all. It also can't see
  anything behind a login, and diffs are a line-level set comparison, not a sequential
  diff - a page that gets reordered without any real content change won't be reported as
  changed (this is deliberate), but genuinely new content that happens to match old wording
  won't register either.
- **Some competitor sites will block automated checks entirely.** This is expected, not a
  bug - a site behind bot protection (e.g. Cloudflare) can reject requests from cloud/
  datacenter IP ranges like GitHub Actions runners even though the same page loads fine in
  a browser. The dashboard shows this as "could not be checked" for that competitor rather
  than failing the whole run. The correct response is to check that one manually yourself if
  it matters - not to disguise the request (a different User-Agent, etc.) to get past a block
  the site owner deliberately put up.
- **Workflow files (`.github/workflows/*.yml`) cannot be created or edited by the `@claude`
  bot** - GitHub blocks a GitHub App token from touching that path without an explicit
  `workflows` permission grant, as a deliberate security boundary. Changes to workflow files
  need a local Claude Code session (one with your own git credentials, not the issue-driven
  bot) or manual editing via the GitHub web UI. Full detail in `KNOWLEDGE.md`.

## Realistic monthly running cost

At the current scale (2 care-plan clients, competitor tracking off):

- **GitHub Actions**: free - all ten workflows combined run only a few minutes a month
  (daily site checks are the bulk of it, at roughly a minute each), well inside the free
  tier for a private repo.
- **Anthropic API**: roughly a dozen short Claude calls a month (report/growth/social
  drafting plus their QC passes) - a few pence to low single-figure pounds a month.
  The competitor briefing only adds calls once `business.competitors` is populated *and*
  something actually changed, so this stays near zero until you turn that on.
- **Resend**: free - miles under the 3,000 email/month free tier at this client count.
- **Total: realistically £0-5/month**, scaling roughly linearly with client count (a few
  more Claude calls and site checks per client added) - Actions and Resend both have enough
  free-tier headroom that neither is likely to become the binding cost even at 10-20x the
  current client count.
