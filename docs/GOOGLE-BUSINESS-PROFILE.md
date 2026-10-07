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

## If Google already shows a profile with reviews (the HWJ situation)

This is common for trades, and it does not mean anything is broken. When you search a business, Google may show a panel built from public sources (Facebook, MyBuilder, Checkatrade, directory listings) rather than a claimable Maps listing. Those panels show photos and reviews but offer no "Claim this business" link, because there is no listing there to claim - it is an aggregated entity, not a place you can own.

Creating the business at business.google.com was the right move. What happens next depends on whether Google matches your new profile to that existing entity:

| What Google does | How you can tell | What it means |
|---|---|---|
| **Matches it to the existing entity** | After verification, the Reviews section in the dashboard shows the reviews you saw on the panel, and "View on Google" opens the panel you know | You are now managing that entity. The reviews and photos come with it. Nothing else to do. |
| **Creates a separate listing** | Your profile shows 0 reviews, and searching the name may show two similar entries, or the old panel stays separate | You have a duplicate. The reviews sit on the other one. See below. |
| **Nothing matches** (no existing entity at all) | The profile is its own listing, 0 reviews until customers start leaving them | Normal for a business with no public profile history. Nothing to fix. |

### How to check, in order

1. **Is each profile verified yet?** Until verification completes, nothing links and the dashboard will keep showing "pending". Phone or email verification is usually instant where offered; postcard can take up to two weeks.
2. **Open each profile and use "View on Google"** (or search the business from within the dashboard). Does it open the panel with the reviews, or a bare listing?
3. **Compare the review count**: dashboard Reviews tab vs the count on the public panel. Equal means linked. Zero in the dashboard means separate.
4. **If there are two entries**, search the name in Google Maps and look at the map markers - two pins for one business means a duplicate.

### If it is a duplicate

Do not just delete the new one - work out which holds the reviews first.

- **Old entity has the reviews:** try claiming it again now. Businesses often find the "Claim this business" option appears once a matching profile exists in their account. If it does, claim that one and delete the duplicate you created.
- **It cannot be claimed:** request a merge. Google's duplicate-listing troubleshooter is the route: support.google.com/business -> "Fix a problem" -> duplicate listings. Include both listings' names and any links. Google merges the entity and the reviews move with it.
- **Nothing to merge (entity only, no listing):** leave the old panel alone. It fades as the managed listing accumulates its own reviews - which is the thing that actually matters for local search.

### What this means for our tracking

The dashboard and the Places API both key off the **Place ID of the listing you manage**, not the name. Two entities for one business means two Place IDs, and I will pull the one whose rating and review count match what you see when you log in. Once the Places API is enabled I can look up each business by name and phone and tell you which Place ID carries the reviews - that settles the question empirically rather than by eye.

So: no, they will not automatically link. Verification is the linking step, and a merge is the fix if Google treats them as two things. Send me the review counts you see in the dashboard for each of the four and I will tell you which case you are in.

## Part 3 - Getting the numbers into the dashboard

Two routes. They are not exclusive; the first is a quick win and the second is the full picture.

### Route A - Places API (quick, no approval needed)

Gives **rating and review count** per business, checked weekly and shown on the dashboard. The code is already written and tested (`scripts/check_reviews.py`, `reviews.yml`) - it starts working the moment the key exists, and does nothing until then.

**You do four things:**

1. **Enable the API.** Go to https://console.cloud.google.com -> pick the same project you used for Search Console (or any project) -> **APIs & Services -> Library** -> search **Places API (New)** -> **Enable**. It must be the "(New)" one; the legacy Places API will not work with this code.
2. **Turn on billing** for that project (Billing -> link a card). Google requires billing for Maps products. Cost at our scale is a rounding error - four businesses, a handful of lookups a week - and you can cap it: **Billing -> Budgets & alerts -> create a budget of GBP 5** and Google emails you long before anything unexpected.
3. **Create an API key.** **APIs & Services -> Credentials -> Create credentials -> API key.** Then **edit the key -> API restrictions -> Restrict key -> Places API (New)** -> Save. Restricting matters: an unrestricted key that leaks can be used for anything on your bill.
4. **Add it as a secret.** `github.com/dmwebserv/dm-ops/settings/secrets/actions` -> New repository secret -> name `GOOGLE_PLACES_API_KEY`, value = the key.

That is the whole setup. **You do not need to find Place IDs** - the checker resolves each business from its name and area (already configured in `clients.yaml`), prints the resolved ID in the run log, and reports the rating and review count.

**What I need from you after that:** nothing, unless the run log flags a problem. If it finds **several Google listings for one business**, it says so and lists them - that is the HWJ duplicate question answered with data, and you and I decide which listing to track from there.

**If a business shows no rating at all**, that is not an error - it means Google has no reviews for it yet, and the dashboard stays silent rather than showing zero.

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
2. **Places API (New) enabled + billing on + key created and restricted, added as `GOOGLE_PLACES_API_KEY`** (four clicks, detailed in Route A below).
3. **Nothing else** - Place IDs are resolved automatically from the name and area. If the run log reports several matching listings for a business, we pick between them together.
4. Optionally: whether to start the Business Profile API request now (Route B).

## Deliberately not in this doc

- **No review-gating or review-request automation.** Google prohibits selectively soliciting positive reviews, and it is the kind of shortcut that ends in a suspended profile. Asking every customer, every time, is both compliant and better long-term.
- **No purchased reviews, ever.** Same reason, plus it is fraud.
- **No automated replies to reviews.** Replies should sound like the business owner, because that is who customers expect to be talking to.
