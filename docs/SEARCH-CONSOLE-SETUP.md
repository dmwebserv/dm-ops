# Search Console setup - your part

**Time:** about 20 minutes, once per client property.
**Why:** Cloudflare tells you how many people visited. Search Console tells you what they typed to find the site, and how often the site showed up in Google at all. That is the "are they easier to find this month" half of growth - the part a client reads and immediately understands.

The build side is done: a weekly pull (Mondays, 6:30am UTC) archives the numbers into the repo, and the monthly report folds one natural sentence about search into the visitors section. It stays silent until there is something true to say.

**You have four things to do.** Steps 1-2 are per site; steps 3-5 are once.

---

## Step 1 - Get the four properties into Search Console (per site)

Go to **https://search.google.com/search-console** and check whether you already have a property for each domain. You need one for each of:
- `lwppaintingdecorating.co.uk`
- `kcmcleaning.co.uk`
- `hwjvalets.co.uk`
- `dmwebservices.co.uk`

Two types exist, and the type matters later:

| Type | Looks like | Verifies as |
|---|---|---|
| **Domain** (recommended) | `sc-domain:lwppaintingdecorating.co.uk` | One DNS TXT record - covers www, http, https, everything, forever |
| URL prefix | `https://lwppaintingdecorating.co.uk/` | A file on the site, or a DNS record, or a meta tag |

**My recommendation: Domain properties, verified by DNS TXT.** You already control the DNS at IONOS, the record never expires, and it covers every subdomain in one go. It also survives the site moving hosts.

To create one: **Add property -> Domain -> type the bare domain -> Continue -> copy the TXT record -> add it in IONOS DNS.**
- IONOS: Domains & SSL -> your domain -> DNS -> Add record -> Type TXT, host `@`, value = the long string from Google (it starts `google-site-verification=`). Save.
- Back in Search Console, click **Verify**. DNS can take a little while to propagate; if it fails, wait and retry.

> Alternative if you prefer the file method: Google gives you an HTML file to upload. Paste me its **filename and contents** and I will open a PR adding it to the site repo - verification is live the moment it deploys, no DNS waiting.

## Step 2 - Confirm you can see data

A fresh property shows "Processing data" for a day or two. That is normal. The report can't say anything until there is data anyway, so there is no rush.

## Step 3 - Create a service account (once)

This is the identity my fetcher uses. It cannot touch anything except the Search Console properties you explicitly share with it.

1. Go to **https://console.cloud.google.com/** and create a project (name it something like `dm-ops-reporting`). No billing needed for this.
2. **APIs & Services -> Library -> search "Search Console API" -> Enable.**
3. **APIs & Services -> Credentials -> Create credentials -> Service account.**
   - Name: `dm-ops-search-console`
   - Skip the optional roles screens - it needs no project permissions.
4. Open the new service account -> **Keys -> Add key -> Create new key -> JSON.** A file downloads. Keep it safe; it cannot be downloaded again.
5. Note the service account's **email address** - it looks like `dm-ops-search-console@dm-ops-reporting.iam.gserviceaccount.com`. You will need it in the next step.

## Step 4 - Share each property with the service account (per site, 30 seconds)

In **Search Console -> your property -> Settings -> Users and permissions -> Add user**:
- Email: the service account address from step 3
- Permission: **Restricted** is enough (read-only reporting)

Repeat for all four properties. This is the step everyone misses - without it, the fetcher politely reports "property not visible to the service account" and carries on with everything else.

## Step 5 - Hand over

Send me:
1. **The exact property strings** as Search Console lists them (copy them from the property selector at the top left - they look like `sc-domain:lwppaintingdecorating.co.uk` or `https://lwppaintingdecorating.co.uk/`). I put these in `clients.yaml`.
2. **The JSON key** as a GitHub secret - do this yourself rather than pasting it in chat:
   - Go to `github.com/dmwebserv/dm-ops/settings/secrets/actions`
   - **New repository secret**, name exactly `GSC_SERVICE_ACCOUNT_JSON`
   - Paste the entire contents of the downloaded JSON file, or a base64 copy of it (both work; that is what the code accepts, in case the secret box mangles the multi-line JSON). On a Mac: `base64 -i ~/Downloads/yourkey.json | pbcopy`.

Then I run the first pull by hand to prove it end to end, and it lands automatically every Monday after that.

---

## What happens next

| When | What |
|---|---|
| Straight after the first pull | Numbers archived weekly into `logs/search-console/` (16 months of history lives at Google, so nothing is ever lost) |
| First monthly report after that | One sentence folded into the visitors section, when the data supports it |
| If a site gets no search traffic yet | Nothing is claimed at all - never "0 clicks", which would read as bad news rather than "not found yet" |

## Worth knowing

- **Extra permission you don't need:** no Google Analytics, no ads, nothing else. One API, read-only, four properties.
- **Data lags 2-3 days.** Always has on this API. The window is 28 days, so it does not matter.
- **Quota:** 1,200 queries a day on the free tier; this uses a handful a week.
- **Revoking later:** remove the service account from each property (30 seconds) and/or delete the key. Nothing else breaks - the report simply stops mentioning search.
