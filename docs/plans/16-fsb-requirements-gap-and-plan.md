# 16. What FSB asked for on the 1 December call, what Outreach has, and the plan (2026-12-01)

## Status

- **Written 2026-12-01**, from the recording of the FSB walkthrough call. FSB means the membership advisors ("MAs") when they say "advisors".
- Nothing here is built yet. Section 3 is the work, in order. Section 4 lists the decisions the owner needs to make.
- FSB wants the advisors live on **4 January 2027**. That's five weeks from today, with Christmas inside them, so phase 1 is only what advisors need on their first day.

## 1. What FSB asked for, and what we have

**Have** = works today. **Partial** = some of it is there. **Missing** = not built. **Bug** = seen in the call.

| # | FSB asked for | We have | What's there, and the gap |
|---|---|---|---|
| 1 | Roles: administrator, membership advisor, regional manager, each with its own permissions | **Have** | Administration → Roles: custom roles with full / view / none per app. Shown in the call. |
| 2 | Each advisor limited to their postcodes, to keep spending down (about 60 advisors) | **Have** | Per person: postcode districts, plus switches for export and for opening Google details (`services/data_access.py`). The My territory page shows who an advisor may contact and how. |
| 3 | Setting up about 60 advisors | **Partial** | Users can only be added one at a time (`POST /users`, `api/auth.py`). There's no way to add them from a spreadsheet, and no way to give a new advisor the same areas as another one. |
| 4 | A spending limit per advisor | **Missing** | Credits are one wallet for the whole organisation. The only per-person limits are areas, export and Google. Voice has its own per-number limits. |
| 5 | Free data sources, and showing where data comes from | **Have** | Settings → Data sources, and "Where your data comes from" on lists (plans 14 and 15). |
| 6 | Import an event list, with column matching | **Have** | Lists → Import, with suggested column matches. The call imported 441 rows. |
| 7 | TPS / CTPS check before calling | **Have** | "Check TPS/CTPS" on Lists and in Find Leads. Worked on live in the call. |
| 8 | Flag dissolved companies in imported data (Market Location data had dissolved companies with live phone numbers) | **Have, as a manual step** | "Check & improve" matches each row to the register and marks it "Closed or dissolved". Enrichment then skips companies that have ended (`accounts/useLeadAccounts.js`). It doesn't run by itself when a list is imported. |
| 9 | Google live search, view only, no download | **Have** | Google values can be viewed but not stored or exported (plan 10). Found while recording the demo: the export dialog doesn't say these values are left out. |
| 10 | Supplier terms enforced in the platform | **Partial** | Google's terms are enforced. Terms for Experian, Market Location, D&B and Apollo aren't written into rules yet. The owner still needs to supply the supplier licence terms. |
| 11 | Experian (better for sole traders; about £3k a month mid tier; start with small regional pieces) | **Missing** | Only a catalogue card ("coming soon") and a key form. The form tests that the key works by asking Experian for a token (`api/own_keys.py`); no data is pulled. A file Experian sends us could be loaded today as a file data source (plan 15, `bulk_mode: "folder"`). |
| 12 | Market Location (FSB uses it now; few email addresses) | **Missing** | Same as Experian. The key is saved untested, because Market Location has no public way to check it. FSB's own Market Location file can come in through Import or a file data source. |
| 13 | Dun & Bradstreet, for cleaning member data | **Missing** | No connector. `dnb.com` only appears in a web-search skip list. |
| 14 | Apollo | **Have** | It's a provider key on the shared gateway. If an organisation has its own Apollo key, that is used first. |
| 15 | Supplier costs passed on at cost, plus a small admin fee | **Partial** | Plans, the margin guard, the cost ledger and own keys exist (plan 11). There's no "supplier cost plus admin fee" line on an invoice. |
| 16 | New companies: "registered in the last 30 / 90 days" | **Partial** | Find Leads → "Reasons to get in touch now" → New company uses a fixed 365-day window (`fit_score.NEW_COMPANY_DAYS`). Age can be set only in whole years. **The register isn't kept up to date:** the Companies House companies were loaded once (6 Oct, plan 14). On live, the newest incorporation date is 23 Nov 2026, and only 2 companies from the last 30 days are held. Today a "last 30 days" filter would find almost nothing. |
| 17 | New director appointed | **Partial** | The "New director" signal (90 days) only works for companies whose directors were already read. The Companies House officer stream that would keep directors current has never run, because there's no stream key ("Updates paused"). |
| 18 | Dissolved companies, and insolvency | **Partial** | Gazette insolvency notices are read: 84 on live, the latest on 28 Nov. That's only for BN companies (`registry_feeds.AREA = "BN"`). Company status changes need the Companies House stream. |
| 19 | A steady feed of these "hot" new businesses for advisors | **Partial** | Saved searches can top up weekly: they add new matches to a list and tell the admins (`services/saved_searches.py`). It isn't daily, doesn't tell the advisor, and can't find anything the register doesn't hold yet (row 16). |
| 20 | Enriching and cleaning existing member data (TPS, email checks) | **Partial** | Import, Check & improve, Enrich contact and the TPS check all work on any list. Member suppression exists (`api/org_policy.py`, `/member-suppression`). The email check looks only at the address's format and whether its domain has a mail server; it doesn't check that the mailbox exists. Email finders only return checked addresses for new finds. |
| 21 | A connection to HMRC | **Missing** | HMRC is only an exclusion category. HMRC's free "Check a UK VAT number" service confirms a VAT number and gives the registered business name and address. **It gives no email addresses** (see section 5). |
| 22 | AI tools for advisors | **Have** | The AI Assistant in the header. It knows an advisor's areas and stays inside them (`data_access.areas_line`). |
| 23 | Raise lead quality from about 3 good leads in 10 to 50–60%, and keep measuring it | **Missing** | Visits, calls, letters and emails are logged (`business_activities`: kind and note), but none has an outcome. So a good-lead rate can't be counted, overall, by source or by advisor. |
| 24 | Intent data and website visitor tracking (like Lead Forensics) | **Missing** | Nothing in the code. |
| 25 | In the call (05:26) the admin's search said "Your account is limited to: BN" until they signed in again | **Bug, not yet reproduced** | Sign-in tokens are kept per browser tab (`api/authStore.js`, sessionStorage). Server caches include the person's areas in their key (`tenant_policy.hash`, `"user": user_districts`). So it isn't tabs or caches mixing two people. Suspects: the screen keeping the access details of the person who was signed in earlier in that tab, or the organisation's own area lock applying when the admin check misses (`Policy.for_user`, `lift_geo`). |

## 2. What advisors need on 4 January

An advisor's day should be:
1. Open My territory and see the businesses that are **new in their areas** first.
2. Screen them (TPS, still trading) and call or visit.
3. Record **how it went**.

Admins and regional managers should be able to see the good-lead rate rise from the first week. Everything in phase 1 serves that day. Everything else can follow after go-live.

## 3. The plan

Sizes: **S** is up to a day, **M** is 2–4 days, **L** is 1–2 weeks. Phase 1 adds up to about three weeks of work. That's tight but possible before 4 January, as long as decisions 1–3 come back this week.

### Phase 1: before 4 January (must-have)

| Step | What | Size |
|---|---|---|
| 1.1 | **Daily intake of new companies and directors from Companies House.** Switch the stream on (it needs a free stream key: Platform keys → Leads → Official registers; plan 15). Change `registry_feeds` so that a new company in a followed area is **added to the register**, not only logged as an event, and so the officer stream updates directors. "Followed areas" becomes every area that customers' advisors cover (FSB's districts), not the fixed `"BN"`. Fill the gap since the 6 Oct load with the Companies House advanced search (filtering by incorporation date), so the 30 / 90-day filters have data from day one. A daily job checks that the stream is alive and alerts staff if not. | L |
| 1.2 | **Time windows on the signals:** "Registered in the last 30 / 90 / 365 days" and "New director in the last 30 / 90 days", sorted newest first. Saved searches keep the window. | S |
| 1.3 | **"New in your areas" on My territory,** plus a daily top-up option for saved searches that tells the advisor who owns the search, not only the admins. | M |
| 1.4 | **Check for dissolved companies when a list is imported:** run the free register part of Check & improve straight after an import. Show an "Ended" label on those rows, and keep them out of call lists and campaigns. | S |
| 1.5 | **Fix the admin "limited to BN" message** (row 25). Reproduce it first: sign in as `fsbuser`, sign out, sign in as `fsbadmin` in the same tab, then search Oxford. | S |
| 1.6 | **Add advisors from a spreadsheet:** name, email, role and districts per row. Check every row first, then send invites. "Same areas as" another advisor as a shortcut. | M |
| 1.7 | **An outcome on every logged contact:** Good lead / Not interested / Wrong number / Ceased trading / Call back / Became a member (wording: decision 3). Admins see a **good-lead rate** by source, by advisor and by week. Regional managers see their own advisors' rates. This sets the baseline in week one. | M |
| 1.8 | **Tidy-ups FSB will see:** the export dialog says Google values are left out. The Companies House card stops showing "Updates paused" once 1.1 runs. The keep rule shows under Exclusions → Recent changes (from the demo notes, `docs/fsb-demo-video-script.md`). | S |
| 1.9 | **Before 60 advisors join:** real email addresses for `fsbadmin` / `fsbuser`, and both choose a new password (waiting on the owner since plan 12). | S |

### Phase 2: January–February

| Step | What | Size |
|---|---|---|
| 2.1 | **Monthly credit limit per advisor,** and per region for regional managers. Alerts at 80% and 100%, with an optional pause. The admin can raise it. | M |
| 2.2 | **Market Location and Experian, file first.** Load a regional sample from each (FSB mentioned Reading, Oxford, High Wycombe and Amersham) as a file data source. Measure how many match a Companies House company, how many sole traders are new, and how many have email addresses and phone numbers. Only build an API connector for a supplier the numbers favour. | M each |
| 2.3 | **Mailbox-level email checks** for cleaning member data: one checking supplier on the gateway, priced on the rate card, run from Check & improve. | S–M |
| 2.4 | **HMRC VAT number check** in Check & improve. Free, but it needs an HMRC developer app. Confirms the business name and address for sole traders who have a VAT number. | S–M |
| 2.5 | **Supplier terms as rules,** once the licence terms are known: what each supplier lets us store, show and export (as for Google today). | M |
| 2.6 | **"Ended" labels on saved lists and in My territory,** from Companies House status changes and Gazette notices for every followed area (builds on 1.1). | S |

### Phase 3: later, with partners

| Step | What | Size |
|---|---|---|
| 3.1 | **Dun & Bradstreet connector** for member data, if FSB signs its one-year D&B contract (the "two streams" model from the call). | L |
| 3.2 | **Intent data and website visitors:** connect a provider FSB chooses (Lead Forensics / Leadfeeder type) rather than build one. Show "visited your site" as a reason to get in touch. This needs a tracking snippet on FSB's site and cookie consent (PECR). | L |
| 3.3 | **Lead quality over time:** a monthly trend of the good-lead rate by source, to show where 3 in 10 is heading (builds on 1.7). | S |
| 3.4 | **Supplier cost plus admin fee on the invoice,** for suppliers we buy for a customer. | M |

## 4. Decisions needed from the owner

1. **Which areas to follow** for the daily Companies House intake: only the districts FSB's advisors cover, or the whole UK? Following the whole UK costs more storage and processing. Recommended: every customer's districts now, the whole UK later.
2. **Companies House keys:** who registers the free streaming key and the API key on the Companies House developer hub (one of each per account).
3. **Outcome wording** for advisors (step 1.7), and which outcomes count as a "good lead".
4. **Credit limit per advisor:** how much per month, and who may raise it (step 2.1).
5. **Experian and Market Location samples:** who asks for the regional files, and under what licence (may we store, show and export the data?).
6. **Admin fee** on supplier costs passed on: what percentage, and whether it's shown on the invoice.
7. **Intent data:** FSB's choice of provider, or leave it out of year one.
8. **HMRC VAT check:** worth doing in year one?
9. **Regional managers:** which advisors belong to which region (needed for step 1.7's regional view and step 2.1's regional limits).

## 5. Corrections to what was said in the call

- **HMRC gives no email addresses.** Its VAT check confirms a VAT number and the business's registered name and address. Nothing more.
- **"Companies registered in the last 30 days" depends on step 1.1.** Until then the register stops at the one-off Companies House load, so the filter would show almost nothing.
- **Experian isn't connected.** There's only a key form, and no data comes from it yet.
- **Google live search:** values can be viewed but not downloaded or stored. That matches what was said, and the export dialog should say so too (step 1.8).
