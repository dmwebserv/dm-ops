# Where the dashboard lives, and how to view it

The dashboard is a single self-contained HTML page (`dashboard/index.html`), rebuilt by the `dashboard.yml` workflow every Monday at 7am UTC. All the data is baked into the page - there is no server, no database, nothing to keep running.

The catch: **dm-ops is private, so GitHub will not render the page for you.** Opening `dashboard/index.html` in the repo shows the source code, not the dashboard. That is GitHub's behaviour for any HTML file in a repository, and it is why this doc exists.

Three ways to see it, cheapest first.

---

## Option 1 - Download it from the latest workflow run (works today, zero setup)

1. Open the repo's **Actions** tab.
2. Tap **Business Dashboard** in the left column, then the most recent run.
3. Under **Artifacts**, download **dashboard**.
4. Unzip it and open `index.html` in any browser. On a phone, this means saving the file and opening it from Files - workable, not lovely.

Every weekly run attaches a fresh copy, and GitHub keeps them for 90 days. This is the fallback that always works, even if nothing else is set up.

## Option 2 - Ask me anytime

At the start of a session, say "show me the dashboard" and I will open the latest committed copy right here in the chat. The data is embedded in the file, so it renders fully.

## Option 3 - A real URL you can bookmark (recommended, ~15 minutes once)

Cloudflare Pages (free) can host the dashboard at a stable address like `dm-ops-dashboard.pages.dev`, refreshed automatically by the weekly workflow. **Protected by Cloudflare Access**, so it asks for your email before showing anything - which matters, because the page contains your MRR, client contact details and revenue figures. A public dashboard URL would be a genuinely bad idea.

### Step A - create the Pages token

1. Go to **https://dash.cloudflare.com/profile/api-tokens** -> **Create Token** -> **Custom token**.
2. Permissions: **Account -> Cloudflare Pages -> Edit**. Account Resources: your account.
3. Create and copy the token (starts `cf_`).

> This is a different token from the analytics one. Keeping them separate means the analytics token stays read-only - a leaked analytics token could never publish anything.

### Step B - give the workflow the token

`github.com/dmwebserv/dm-ops/settings/secrets/actions` -> **New repository secret**:
- Name: `CLOUDFLARE_PAGES_API_TOKEN`
- Value: the token from Step A

**That is the whole setup on the repo side.** The workflow already has the deploy step written; it is skipped while this secret is absent, and starts working the moment it exists. No code change needed, nothing to tell me.

### Step C - first run creates the project

Trigger the workflow once (**Actions -> Business Dashboard -> Run workflow**). The deploy step creates the Pages project on first use and prints the URL it publishes to, something like `https://dm-ops-dashboard.pages.dev`.

### Step D - lock it behind Access (do not skip)

1. **https://one.dash.cloudflare.com** -> choose a team name (anything, e.g. `dmwebservices`) -> free plan.
2. **Access -> Applications -> Add an application -> Self-hosted.**
3. Application domain: the `dm-ops-dashboard.pages.dev` address from Step C.
4. Policy: **Allow** -> Include -> **Emails** -> your email address. That is you; nobody else.
5. Save. Now the URL emails you a one-time code before showing anything.

Once that is on, bookmark it on your phone. It refreshes every Monday morning without you doing anything.

---

## What is on the dashboard

- **Top row**: MRR, care plan clients, 30-day uptime, checks run, reports awaiting you, plus - once there is data - total visits and total enquiries across clients.
- **Per client card**: response time, certificate days left, flags, traffic (visits/page views/enquiries), and the Google rating and review count once the Places API is connected.
- **Weekly uptime sparkline**, **growth view** (SEO findings + PageSpeed per site), **queue** (reports held for review), **competitors**, and a **systems view** showing whether every workflow is running - so silence can never look like all-clear.

Every number has one rule in common: **absent, never zero.** If a figure cannot be measured yet, the dashboard says so or shows nothing. It will never turn "we have not measured this" into a convincing-looking 0.
