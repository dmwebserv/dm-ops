# Cloudflare Web Analytics - setup walkthrough

> **Status: done 7 October 2026.** Danny created the four sites and supplied the
> snippets. The tags and account ID are in `clients.yaml` (PR #104) and the
> beacons are in PRs on the four site repos. The only step left is the API
> token below (Step 3/5) plus the GitHub secret - kept here for reference and
> for onboarding future clients.

**Time:** ~10 minutes of clicking, then one command, then I do the rest.
**Why we're here:** the monthly reports can't say "you had 244 visits and 7 enquiries" until the sites are being counted. This is the only thing standing between us and that.

---

## Why you're seeing "add a domain" and "add JS to each site"

Cloudflare offers Web Analytics in two modes:

| | **Not proxied** (your case) | Proxied |
|---|---|---|
| Your site keeps its current DNS (IONOS) and host (GitHub Pages) | ✅ nothing changes | ❌ you'd move DNS to Cloudflare |
| How it counts | A one-line JS snippet you add to the site | Cloudflare injects it automatically |
| Setup | Add each hostname, paste a snippet | Point DNS at Cloudflare first |

**Your sites are on IONOS DNS + GitHub Pages, so nothing is proxied.** That's good - no DNS migration, no risk to live sites, nothing to break. It just means the snippet is a manual addition, which is exactly what I'm here for.

**Free tier:** 10 sites for non-proxied. You have 4 (lwp, kcm, hwj, dmws) - room for six more clients before it costs anything.

---

## Step 1 - Create a Cloudflare account (2 min)

1. Go to **https://dash.cloudflare.com/sign-up**
2. Email + password. **Use an address you'll keep for years** - the business address, not a personal one you might lose.
3. Verify the email.
4. When it offers to "add a site" / asks for a domain, **you can skip that**. You do *not* need to add your domains as zones. Web Analytics works without it.

## Step 2 - Add the four sites (3 min)

1. In the dashboard, go to **Web Analytics** (left sidebar - if you don't see it, use the search box at the top).
   Direct link: **https://dash.cloudflare.com/?to=/:account/web-analytics**
2. Click **Add a site**.
3. It asks for a hostname. Type the domain **without** `www.` and **without** `https://`:
   - `lwppaintingdecorating.co.uk`
   - `kcmcleaning.co.uk`
   - `hwjvalets.co.uk`
   - `dmwebservices.co.uk`
4. After typing, a suggestion box appears - **click it, then Done**. (This is the step that catches people out: the box looks like helper text but you have to click it.)
5. Do that four times. You'll end up with four cards on the Web Analytics page.

> If it insists on a plan or asks about proxies, you're in the wrong place - Web Analytics is separate from the "add a site/zone" flow. Use the direct link above.

## Step 3 - Get an API token (3 min)

This lets me do the rest in one command instead of you repeating setup four times.

1. Go to **https://dash.cloudflare.com/profile/api-tokens**
2. **Create Token** → scroll to **Create Custom Token** → **Get started**
3. Name it `dm-ops analytics`
4. **Permissions** - one row is now enough (the sites exist, so only reading is needed):
   | Row | Value |
   |---|---|
   | Account * Account Analytics * **Read** | *(reads the visitor data; read-only is correct)* |

## Step 4 - Find your Account ID (30 sec)

You need one more string. Easiest way:

- On the **Web Analytics** page, look at the browser address bar. It looks like:
  `dash.cloudflare.com/**a1b2c3d4e5f60718...**/web-analytics`
- That long hex chunk is your **Account ID**. It's also shown in the right-hand panel of the dashboard home.

## Step 5 - Send me the two values

Post these in the chat:

```
CLOUDFLARE_ACCOUNT_ID: <the long hex string>
CLOUDFLARE_API_TOKEN: <the cf_ token>
```

**What I'll do with them** (nothing else):
1. Verify the four sites/tags line up and run the first pull. (The script that creates sites stays in the repo for future clients - it needs the write permission, which is why the token below now only needs Read.)
2. Add `CLOUDFLARE_API_TOKEN` as a **GitHub secret** in dm-ops (so the daily 9am pull starts working) - that needs one more click from you or I'll give you the exact steps.
3. Open PRs adding the snippet to each client site.
4. Test one end-to-end: confirm data appears in Cloudflare, then confirm my pull reads it.

## Step 6 - Revoke the token (optional, anytime)

Once the sites are set up and the secret is in GitHub, the token in chat has done its job. You can rotate or delete it at the same URL as step 3. The GitHub secret keeps working independently.

---

## What happens after that

| When | What |
|---|---|
| Minutes after the snippets land | Cloudflare starts counting (bot-filtered, cookieless) |
| 5+ days of data | Reports *may* include visitors - below that, we show nothing rather than a misleading figure |
| ~1 month | First proper "Your visitors" section with month-on-month comparison |
| Every day at 9am | dm-ops archives that day's figures, so nothing is lost to Cloudflare's 30-day window |

**What you'll get in the email** (real example of the wording):
> **Your visitors**
> Your site had 244 visits in October, from 317 page views. Most people looked at the homepage and your gallery. Around two thirds of visitors came from Google, and about 80% were on mobile. Seven enquiries came through the website form. This is the first month we have full visitor data, so next month we'll be able to show how it has changed.

---

## Questions you might have

**Does this need a cookie banner?** No. Cloudflare's analytics sets no cookies and stores nothing on the visitor's device - that's why we chose it. Your privacy policies say "no analytics cookies", which stays true. (hwj's policy has already been updated to say this explicitly.)

**Will it slow the sites down?** Negligibly - one small deferred script. The weekly PageSpeed check will tell us if it ever costs more than a fraction of a point.

**What about Google Analytics?** Not needed. The one thing GA4 would add is click-level events (phone/WhatsApp taps). Enquiries are already counted via the thanks-page view, which is the number that actually matters to a trade business.

**Can I see the data myself?** Yes - the Web Analytics page in your Cloudflare dashboard is a nice live view. The reports just take the same numbers and put them in front of the client with context.
