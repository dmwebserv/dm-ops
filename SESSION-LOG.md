# SESSION LOG - dm-ops

**This file is the single source of truth for "where are we up to".**
It lives in the repo so any session (this chat, a new chat, Claude Code, any other tool)
picks up in exactly the same place. **Update it after every meaningful change** - see
"How to use this file" at the bottom.

**Last updated:** 7 October 2026 (Cloudflare analytics integration built)

---

## ▸ CONTINUATION PROMPT (copy this into a new session)

```
I'm Danny (dmwebserv). This repo, dm-ops, is my business automation: it monitors my
client sites daily, scans their SEO weekly, and writes/sends monthly health reports.

Before doing anything else, read these three files in order:
  1. SESSION-LOG.md   <- current status, decisions, and next steps (this file)
  2. KNOWLEDGE.md     <- business context, brand standards, technical conventions, lessons learned
  3. docs/OPERATING-GUIDE.md  <- how every workflow works, secrets, how to add a client, known limits

Then summarise in five lines: where we are, what's next, and anything I need to do
manually (tokens, Google/Cloudflare setup, client actions).

Ground rules:
  - Never anything destructive without a verified backup first.
  - Client emails must never promise or imply work (content_guard.py enforces this - keep it).
  - test_mode stays ON until I explicitly say otherwise.
  - Danny's day-job project (silvertonbuildersmerchants.com) is NOT a client - never in clients.yaml.
  - Don't hardcode config in scripts; business-wide under business:, per-client under clients: in clients.yaml.
  - Tell me plainly when I'm wrong, and say when you're unsure.
```

---

## Current status

**All merged to `main` as of 7 Oct 2026:**

| Area | State |
|---|---|
| Site monitoring | Twice daily (8am + 6pm UTC): uptime, SSL expiry, domain expiry (RDAP), homepage links, sitemap inner-page crawl, form depth (endpoint + success page + honeypot), response time. Retries before alarming. One rolling GitHub issue, auto-closes when clear. |
| SEO scan | Weekly: title/meta/H1/alt/OG/viewport/robots/sitemap/word count **plus Google PageSpeed** (mobile score, LCP, CLS, TBT, page weight) - needs `business.pagespeed_api_key` (set). |
| Monthly report | Claude-drafted, guest by Danny, checked by a deterministic promise guard + a QC pass, emailed via Resend with a **branded PDF attached**. Holds for review on anomalies. |
| Analytics | Cloudflare Web Analytics (cookieless). Daily pull at 9am into `logs/analytics/`. Report gains a "Your visitors" section: visits, page views, top pages, sources, devices, **enquiries** (success-page views), and month-on-month once two periods exist. Honest by design: no figures at all until a client has a site_tag and 5+ days of data (never a false zero). **Waiting on the Cloudflare account + API token.** |
| Dashboard | Weekly rebuild: revenue, client health, uptime sparkline (per-day), SEO findings **+ PageSpeed strip**, competitors, review queue, workflow status. |
| Heartbeat | `business.heartbeat_url` pinged after each successful check run (healthchecks.io). |
| Onboarding | `python3 scripts/add_client.py ...` adds a client + prints the full checklist. |
| Clients configured | `lwp` (care plan), `kcm` (care plan), `hwj` (care plan, recent), `dmws` (monitoring only, no reports). |
| Test mode | **ON** - all emails go to Danny. Nothing reaches clients until explicitly switched. |

**Open in the repo:** issues #5 and #10 (old, low priority).

---

## History (newest first)

| Date | Change | Notes |
|---|---|---|
| 7 Oct 26 | **Cloudflare Web Analytics integration built** | `fetch_analytics.py` + `analytics.yml` (daily 9am pull), visitor section in the report prompt, visitor stat row in the email, visitor cells in the PDF. Waiting on Danny's Cloudflare account + token before it can pull real data. |
| 7 Oct 26 | **PDF + onboarding merged** (PR #99) | Branded PDF attached to every report: Inter embedded, `dm.` mark, #101513, period label, stat strip. `add_client.py` one-command onboarding with checklist. |
| 7 Oct 26 | **Rounds 2+3 brought into main** (PR #98) | The stacked PRs (#95-#97) had merged into each other's branches, not main. Fixed, verified conflict-free, now all on main. |
| 7 Oct 26 | **Shortlist round 3** (PR #97) | Sitemap inner-page crawl (8 pages x 15 links, records the page), twice-daily checks (history files now timestamped), honeypot check, dashboard PageSpeed strip, HWJ + dmws onboarded, Silverton excluded. |
| 7 Oct 26 | **Monitoring round 2** (PR #96) | Form depth check, domain expiry via RDAP, optional heartbeat, PageSpeed/Core Web Vitals in the weekly scan. |
| 7 Oct 26 | **Weak spots round 1** (PR #95) | Fixed the KCM `/cdn-cgi/` false positive (firing daily since 31 July), added `content_guard.py` (caught promises in 10 of 44 historical drafts), scoped `force_send_for_testing` to test mode, rolling issue notifier, fetch retries, per-client send isolation. |
| 7 Oct 26 | **71 duplicate issues closed** | All were the same Cloudflare false positive; every one had been test-mode only. Each got an explanatory comment. |
| 7 Oct 26 | **Repo made private** | It had been publicly readable (client emails, MRR, dashboard, reports). Now private; flagged in KNOWLEDGE.md's Security posture section. |

---

## Decisions (don't re-litigate these)

- **Silverton Builders Merchants is Danny's day-job work - never a client, never in reporting.**
- **dm-ops must stay private.**
- **Analytics platform: Cloudflare Web Analytics** (decided 7 Oct). Cookieless - so no consent banners on client sites, and the privacy policies' "we don't use analytics cookies" line stays true. Enquiries are measurable via thanks.html page views. Free.
- **PDF branding:** minimal - `dm.` mark, Inter, #101513, period included. (Idea noted: per-client logo next to the client name at the top - waiting on logos.)
- Automated client comms never promise or imply work - only "has been flagged" / "is being looked into".
- Low-risk service keys (PageSpeed, heartbeat) live in `clients.yaml`; anything that can act as the business (email sending, tokens that write) goes in **GitHub Secrets** only.

---

## Next steps

### In progress - analytics (Cloudflare Web Analytics)
1. **Waiting on Danny:** Cloudflare account + API token with Account > Web Analytics:Edit and Account Analytics:Read (see "Manual setup queue" below).
2. Then (Danny or the bot, ~10 minutes): create Web Analytics entries for lwp/kcm/hwj/dmws, collect the site tags into `clients.yaml`, and add the beacon snippets to the client sites (PRs on those repos).
3. Daily pull already built and tested (`fetch_analytics.py`, mock-tested parsing + all "no data" rules).
4. Report/email/PDF visitor sections already built and tested end-to-end.
5. Remaining: dashboard traffic strip; retire hwj's dormant GA4 loader + consent banner (PR opened).

### Then
6. **Warmer monthly email** - prompt + template rewrite; show Danny a sample before it goes live.
7. **Uptime sparkline** in the email (folds into the redesign).
8. **Search Console** - verification + service account; clicks/impressions/queries into the same email section.
9. **Google Business Profile** - per-client claim/verify checklist + API access request.
10. **PDF with client logo** next to the client name (needs logos from clients).

### Studio backlog (smaller)
- Client sitemaps list only 2 pages each - adding real pages improves crawl + SEO (do in the client-site repos).
- KCM + HWJ forms use raw-email FormSubmit endpoints (scrapeable) - LWP already uses the hashed form. Fix in site sessions.
- Sweep old branches.
- Decide close/keep issues #5 and #10.

---

## Manual setup queue (things only Danny can do)

| # | Task | Why | Status |
|---|---|---|---|
| 1 | Cloudflare account (free) + API token: Account > Web Analytics:Edit + Account Analytics:Read | Enables Web Analytics for all client sites and lets the daily pull read them | **Waiting** |
| 2 | Restrict the PageSpeed API key to the PageSpeed API in Google Cloud console | Hardening (optional) | Not started |
| 3 | Get client logos (lwp/kcm/hwj) | PDF header idea | Not started |
| 4 | Search Console properties + access for each client | Later phase | Not started |

---

## How to use this file

- **After every meaningful change** (any merged PR, config change, decision): add a row to History, update Current status, adjust Next steps.
- Anyone picking up work - human or AI - should read the continuation prompt at the top first.
- Keep it factual and short. This is a handover document, not a changelog of every commit (git log does that).
