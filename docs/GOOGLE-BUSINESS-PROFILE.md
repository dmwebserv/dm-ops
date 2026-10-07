# Google Business Profile - claim status and review tracking

**Why it matters more than the website, for a trade business:** when someone searches "painter near me", Google shows the map pack before any website. A claimed, complete, well-reviewed profile is often the difference between the phone ringing and not - more than anything on the site itself.

**What this doc is:** the checklist to get all four businesses claimed and consistent, plus the two ways to pull ratings and review counts into the dashboard. It is mostly a list of things only you can do or check, because Google ties profiles to a person's Google account.

---

## Part 1 - Claim status, per business

Fill this in (or just tell me the answers and I will keep it here). A profile can be in four states:

| Business | Profile exists? | Claimed? | Verified? | Notes |
|---|---|---|---|---|
| LWP Painting & Decorating | | | | |
| KCM Cleaning | | | | |
| HWJ Valets | | | | |
| DM Web Services | | | | |

### The two-minute check (do this first)

**Fastest route - one page for everything you already manage:** go to **business.google.com** while signed in to the Google account you would have used. Every profile you manage is listed there, with its verification state. If a business is missing from that list, it is either unclaimed or claimed under a different account.

**Symptom check per business** - search Google Maps for these exact phrases and look at what appears:

| Business | Search for | What to look for |
|---|---|---|
| LWP Painting & Decorating | `LWP Painting & Decorating Clacton` | No panel at all = no profile yet. Panel with "Claim this business" = exists, unclaimed. |
| KCM Cleaning | `KCM Cleaning Clacton-on-Sea` | as above |
| HWJ Valets | `HWJ Valets Colchester` | as above |
| DM Web Services | `DM Web Services Southend` | as above |

If signed in as a manager, an unmanaged-looking panel shows **"Own this business?"** instead of "Claim this business" - clicking that takes you straight to verification.

**Also worth grabbing while you are there** - for each business that has a profile, note the **star rating and review count** (it is the first thing on the panel). That is the number the dashboard will eventually track, and having it now gives us a baseline to compare against.

**If unclaimed:** `business.google.com` -> Add your business -> name, address/service area, phone, website -> request verification. Google may offer phone/email/video verification immediately; postcard is the fallback and takes up to two weeks. **Service-area businesses** (no shopfront - likely all of these) should hide the address and set a service area instead; otherwise Google treats a home address as a public listing, which is both a privacy and a ranking problem for trades.

## Part 2 - The five things that make the most difference

Once claimed, these are the levers that move the needle for a local trade, in order:

1. **Primary category** - get it exact ("Painter", "Carpet cleaning service", "Car wash"). Wrong category = invisible for the searches that matter. Secondary categories can be added.
2. **Reviews** - the single biggest factor people actually look at. Ask every happy customer; reply to every review, good or bad, within a couple of days. A steady trickle beats a burst.
3. **Photos** - 10+ real job photos. Profiles with photos get far more clicks; stock images do nothing.
4. **NAP consistency** - the name, address and phone on the profile must match the website's footer and the contact page exactly. Mismatches split Google's confidence in the business.
5. **Opening hours + service area** - filled in and correct, including holiday closures.

## Part 3 - Getting the numbers into the dashboard

Two routes. They are not exclusive; the first is a quick win and the second is the full picture.

### Route A - Places API (quick, no approval needed)

Gives **rating and review count** per business. Roughly five minutes to set up once, then weekly automatic checks - a review count that jumps or a rating that slips is exactly the sort of thing worth seeing on the dashboard without hunting for it.

What it needs:
1. In the same Google Cloud project as the Search Console service account, enable **Places API (New)**.
2. Enable billing on that project (required by Google for Maps products). Cost for our usage is nil in practice - a handful of calls a month, well inside the monthly free credit.
3. Create an API key, restrict it to Places API, and add it as the `GOOGLE_PLACES_API_KEY` GitHub secret.
4. Send me each business's **Place ID** (I will give you a one-line way to find them, or you can use Google's Place ID Finder).

### Route B - Business Profile API (full picture, needs Google's approval)

Gives **calls, direction requests, website clicks, and the actual review content** - not just the count. Google gates this behind an access request form, and approval takes days to weeks, so it is worth starting early rather than waiting until everything else is done.

What it needs:
1. Submit the access request at the Business Profile API developer page, naming the Cloud project.
2. Once granted, each business's profile must grant your Google account manager access (you likely already have this if you claimed it).
3. Tell me when it is approved and I will build the richer pull - same weekly pattern as the analytics and search pulls.

**My recommendation:** do Route A now (it is nearly free and removes the "how are the reviews going" blind spot), and submit the Route B form in parallel so the approval clock is running. Nothing else in the system waits on either.

---

## What I need from you

1. **The claim status table above** - even "I don't know yet" is a useful answer, and I can talk you through checking all four in five minutes.
2. **Permission to enable Places API + billing** on the existing Google Cloud project (Route A), then the API key as a secret.
3. **The Place IDs** for the four businesses, once the API is on.
4. Optionally: whether to start the Business Profile API request now (Route B).

## Deliberately not in this doc

- **No review-gating or review-request automation.** Google prohibits selectively soliciting positive reviews, and it is the kind of shortcut that ends in a suspended profile. Asking every customer, every time, is both compliant and better long-term.
- **No purchased reviews, ever.** Same reason, plus it is fraud.
- **No automated replies to reviews.** Replies should sound like the business owner, because that is who customers expect to be talking to.
