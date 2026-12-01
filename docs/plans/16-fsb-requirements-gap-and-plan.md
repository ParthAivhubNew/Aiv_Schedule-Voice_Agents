# 16. The FSB call on 1 December: what FSB asked for, what we promised, what Outreach has, and the plan (2026-12-01)

## Status

- **Written 2026-12-01** from the recording of the call where we presented Outreach to FSB. Lines in the transcript are quoted as (mm:ss).
- **How to read it:**
  - What **FSB** said is a requirement.
  - What **we** said is a promise, and the plan has to cover it.
  - "Advisors" means FSB's membership advisors (MAs).
- **Nothing here is built yet.** Section 4 is the work, in order. Section 5 lists the decisions the owner needs to make. Section 6 lists what we said on the call that needs correcting with FSB.
- **FSB wants the advisors live on 4 January 2027.** That's five weeks from today, with Christmas inside them, so phase 1 is only what advisors need on day one, plus what we promised for that date.
- **A follow-up meeting with FSB was arranged for 2 December** (27:29 in the transcript: "We'll see you tomorrow").

## 1. What FSB asked for

| # | FSB's words (paraphrased) | We have | What's there, and the gap | Plan step |
|---|---|---|---|---|
| F1 | Control what advisors are allowed to do (21:06) | **Have** | Administration → Roles: custom roles with full / view / none per app. Per person: postcode districts, plus switches for export and for opening Google details (`services/data_access.py`). | — |
| F2 | Advisors go live on **4 January**, alongside Market Location. "Would they have enough data to work with?" (15:31) | **Partial** | The Companies House register covers the UK. Sole traders (ICO register), the NHS register and postcode data are loaded on live **for BN only** (plan 12, 2026-11-29). FSB's Market Location file isn't loaded. | 1.10 |
| F3 | Market Location's "brand new business" data: a new director, or a company first seen on the register. Advisors pick those first. "Is there a way we can continually give them that?" (17:46–18:24) | **Partial** | Find Leads → "Reasons to get in touch now" has New company (fixed 365 days) and New director (90 days, only for companies whose directors were already read). **Nothing keeps the register up to date:** the Companies House companies were loaded once (6 Oct, plan 14). On live, the newest incorporation date is 23 Nov and only 2 companies from the last 30 days are held. The Companies House stream has never run (no key, "Updates paused"). Saved searches top up only weekly and only tell admins (`services/saved_searches.py`). | 1.1, 1.2, 1.3 |
| F4 | Upload a list from an event, run the checks, then start campaigns (10:00) | **Have** | Lists → Import with column matching, then Check & improve, TPS/CTPS, then Email campaigns / Journeys. | 1.4 |
| F5 | Is Experian better than Market Location? Market Location is short of email addresses (11:57, 12:27) | **Missing** | Experian and Market Location are only catalogue cards ("coming soon") with key forms (`api/own_keys.py`); no data is pulled. A file from either supplier can be loaded today as a file data source (plan 15, `bulk_mode: "folder"`). | 2.2 |
| F6 | Experian's own proposal was over £300,000, so FSB isn't considering it (13:04) | — | That's why we suggested small regional samples (see P5). | 2.2 |
| F7 | Dun & Bradstreet for cleaning and enriching member data: a one-year contract with D&B for members, alongside us for advisors, "two streams" (25:02) | **Missing** | No D&B connector. | 3.1 |
| F8 | "Make that really clear": how the two streams work and how we operate (25:33) | **Missing** (not software) | Nothing written for FSB's stakeholders yet. | 1.11 |
| F9 | Show the data sources, explain how they expand, show the AI tools; give advisors a better experience than they have now (23:04) | **Have** | Data sources, "Where your data comes from" on lists, the AI Assistant (which knows each advisor's areas). | 1.11 |
| F10 | **Intent data and website visitor tracking**, like Lead Forensics (27:41) | **Missing** | Nothing in the code. | 3.2 |
| F11 | "Someone who keeps it moving forward" after Market Location (28:09) | — | That's the partnership promise (P13, P14). | 3.3 |

## 2. What we promised in the call

| # | What we said | We have | What's there, and the gap | Plan step |
|---|---|---|---|---|
| P1 | Two logins FSB can use to try Outreach for themselves (01:33) | **Partial** | `fsbadmin` and `fsbuser` exist, but their passwords are probably still the ones in the source code, and their email addresses (`@outreach.com`) aren't real (plan 12). | 1.9 |
| P2 | Create one user per advisor (about 60), each limited to their postcodes, "to avoid overspending" (04:27) | **Partial** | Postcode limits work. Users can only be added one at a time (`POST /users`, `api/auth.py`). | 1.6 |
| P3 | Limiting advisors "will also save you a lot of money" (21:10) | **Partial** | Areas limit what an advisor can see, but credits come from one wallet for the whole organisation. There's no spending limit per advisor. | 2.1 |
| P4 | The free sources are covered by default in whatever price we agree (10:28) | **Have** | Free registers on Settings → Data sources. Free means nothing is charged per record. The price itself is a commercial point (section 3). | — |
| P5 | Connect Experian; start small with regional pieces such as Reading, Oxford, High Wycombe and Amersham, about £3k a month at the middle tier; ask Experian for a quote (11:11–13:25) | **Missing** | See F5. | 2.2 |
| P6 | Connecting a source and dropping it is easy: if Experian doesn't work out, cancel and switch to another (13:56–14:23) | **Partial** | Connectors and the provider gateway make swapping cheap for API suppliers. Experian and Market Location aren't connected yet. | 2.2 |
| P7 | Connect HMRC, free (14:23); "we would have legitimate emails as well in some cases" (15:55) | **Missing** | HMRC is only an exclusion category. **HMRC gives no email addresses.** Its free VAT check confirms a VAT number and the registered business name and address. Correct this with FSB (section 6). | 2.4 |
| P8 | For 4 January: TPS checks, so advisors can call freely (15:55) | **Have** | "Check TPS/CTPS" on Lists and in Find Leads. Worked on live in the call. | — |
| P9 | We can tell you if a company is dissolved; the data FSB shared had dissolved companies with live phone numbers (16:20) | **Have, as a manual step** | "Check & improve" marks "Closed or dissolved", and enrichment skips companies that have ended. It doesn't run by itself on import, and saved lists don't hear about later changes. | 1.4, 2.6 |
| P10 | Google live search: view only, no download (16:32, 22:00) | **Have** | Google values can be viewed but not stored or exported (plan 10). The export dialog doesn't say this yet. | 1.8 |
| P11 | Lead quality from about 3 good leads in 10 to 50–60%, "and we will continue to monitor that" (17:31) | **Missing** | Visits, calls, letters and emails are logged (`business_activities`: kind and note), but none has an outcome, so there's nothing to count. | 1.7, 3.3 |
| P12 | Pick up new director appointments, dissolved companies and newly registered companies. A filter for "registered in the last 90 days", or 30 days for the hottest leads, "more powerful than Market Location" (18:46–19:46) | **Partial** | See F3. Today the filter would find almost nothing. | 1.1, 1.2 |
| P13 | Learn from how advisors use it and keep improving the platform (19:19) | — | Needs the outcomes (P11) and usage numbers to learn from. | 1.7, 3.3 |
| P14 | We'll guide FSB on each supplier's terms and enforce them in Outreach (22:40) | **Partial** | Google's terms are enforced. No rules yet for Experian, Market Location, D&B or Apollo. The owner still needs to supply the supplier licence terms. | 2.5 |
| P15 | Enrich member data: TPS checks, "get the email verified", connect different sources (24:08) | **Partial** | Import, Check & improve, Enrich contact and TPS work on any list. Member suppression exists (`api/org_policy.py`). The email check looks only at the address's format and whether its domain has a mail server, not whether the mailbox exists. | 2.3 |
| P16 | Experian or Apollo where D&B falls short. Fully transparent pricing: FSB pays the supplier directly, or we buy for them and add only a small admin fee (26:44) | **Partial** | Apollo is connected, and an organisation's own Apollo key is used first. Plans, the margin guard and the cost ledger exist. There's no "supplier cost plus admin fee" line on an invoice. | 3.4 |
| P17 | "I can help you with that as well": intent data and website tracking (27:56) | **Missing** | See F10. | 3.2 |

**Also seen in the call:** at 05:26 the admin's search said "Your account is limited to: BN" until they signed in again. Sign-in tokens are kept per browser tab (`api/authStore.js`), and server caches include the person's areas in their key (`tenant_policy.hash`). So it isn't two people's data getting mixed. Suspects:
- the screen kept the access details of whoever was signed in earlier in that tab, or
- the organisation's own area lock applied when the admin check missed (`Policy.for_user`, `lift_geo`).

Plan step 1.5.

## 3. Commercial promises (not software)

These belong in the proposal, not the code. They are listed so nothing said in the call is lost:
- Year one: we are FSB's **technology partner**, supporting the advisors and enriching data. In year two we could also become their data provider (24:32).
- A **monthly retainer** is an option, so FSB doesn't pay everything up front (26:27).
- We'll **help with other development** too, not only data (25:49).
- We'll ask Experian for a quote for a small regional sample (P5), and pass supplier prices on transparently (P16).

## 4. The plan

Sizes: **S** is up to a day, **M** is 2–4 days, **L** is 1–2 weeks. Phase 1 adds up to about three and a half weeks of work. That's tight before 4 January, so decisions 1–3 and 10 are needed this week.

### Phase 1: before 4 January (FSB's day-one needs, and what we promised for that date)

| Step | What | Covers | Size |
|---|---|---|---|
| 1.1 | **Daily intake of new companies and directors from Companies House.** Switch the stream on (it needs a free stream key: Platform keys → Leads → Official registers; plan 15). Change `registry_feeds` so that a new company in a followed area is **added to the register**, not only logged, and so the officer stream updates directors. "Followed areas" becomes every district FSB's advisors cover, not the fixed `"BN"`. Fill the gap since the 6 Oct load with the Companies House advanced search (filtering by incorporation date). A daily check alerts staff if the stream stops. | F3, P12 | L |
| 1.2 | **Time windows on the signals:** "Registered in the last 30 / 90 / 365 days" and "New director in the last 30 / 90 days", sorted newest first. Saved searches keep the window. | F3, P12 | S |
| 1.3 | **"New in your areas" on My territory,** plus a daily top-up option for saved searches that tells the advisor who owns the search. | F3 | M |
| 1.4 | **Check for dissolved companies on import:** run the free register part of Check & improve straight after an import. Mark those rows "Ended" and keep them out of call lists and campaigns. | F4, P9 | S |
| 1.5 | **Fix the admin "limited to BN" message.** Reproduce it first: sign in as `fsbuser`, sign out, sign in as `fsbadmin` in the same tab, then search Oxford. | seen in call | S |
| 1.6 | **Add advisors from a spreadsheet:** name, email, role and districts per row. Check every row first, then send invites. "Same areas as" another advisor as a shortcut. | P2 | M |
| 1.7 | **An outcome on every logged contact:** Good lead / Not interested / Wrong number / Ceased trading / Call back / Became a member (wording: decision 3). Admins see a **good-lead rate** by source, by advisor and by week. Regional managers see their own advisors' rates. This sets the "3 in 10" baseline in week one. | P11, P13 | M |
| 1.8 | **Tidy-ups FSB will see:** the export dialog says Google values are left out. The Companies House card stops showing "Updates paused" once 1.1 runs. The keep rule shows under Exclusions → Recent changes (`docs/fsb-demo-video-script.md`). | P10 | S |
| 1.9 | **Logins FSB can use:** real email addresses for `fsbadmin` / `fsbuser`, and both choose a new password before we share them (waiting on the owner since plan 12). | P1 | S |
| 1.10 | **The same data in every advisor's area as in BN:** load the ICO sole-trader register, postcodes and the other registers on live for every district FSB's advisors cover. Import FSB's Market Location file, matched to Companies House companies, so advisors can work both side by side on day one. | F2 | M |
| 1.11 | **A one-page explainer for FSB's stakeholders** (not code): the two streams (new business through Outreach; member data possibly with D&B), the sources and how they grow, what Google allows, the AI tools, and the year-one partnership. | F8, F9 | S |

### Phase 2: January–February

| Step | What | Covers | Size |
|---|---|---|---|
| 2.1 | **Monthly credit limit per advisor,** and per region for regional managers. Alerts at 80% and 100%, an optional pause, and the admin can raise it. | P3 | M |
| 2.2 | **Market Location and Experian, file first.** Ask Experian for a quote and a regional sample (Reading, Oxford, High Wycombe, Amersham). Load each sample as a file data source. Measure how many match a Companies House company, how many sole traders are new, and how many have email addresses and phone numbers. Report back to FSB, and only build an API connector for a supplier the numbers favour. | F5, F6, P5, P6 | M each |
| 2.3 | **Mailbox-level email checks** for cleaning member data: one checking supplier on the gateway, priced on the rate card, run from Check & improve. | P15 | S–M |
| 2.4 | **HMRC VAT number check** in Check & improve. Free, but it needs an HMRC developer app. Confirms the business name and address for sole traders who have a VAT number. | P7 | S–M |
| 2.5 | **Supplier terms as rules,** once the licence terms are known: what each supplier lets us store, show and export (as for Google today). Plus a short note to FSB on each supplier's terms. | P14 | M |
| 2.6 | **"Ended" labels on saved lists and in My territory,** from Companies House status changes and Gazette notices for every followed area (builds on 1.1). | P9 | S |

### Phase 3: later, with partners

| Step | What | Covers | Size |
|---|---|---|---|
| 3.1 | **Dun & Bradstreet connector** for member data, if FSB signs its D&B contract. | F7 | L |
| 3.2 | **Intent data and website visitors:** connect a provider FSB chooses (Lead Forensics / Leadfeeder type) rather than build one. Show "visited your site" as a reason to get in touch. This needs a tracking snippet on FSB's site and cookie consent (PECR). | F10, P17 | L |
| 3.3 | **Lead quality over time:** a monthly report to FSB on the good-lead rate by source, and on what changed (sources added, filters tuned). | P11, P13, F11 | S |
| 3.4 | **Supplier cost plus admin fee on the invoice,** for suppliers we buy for a customer. FSB can also pay a supplier directly. | P16 | M |

## 5. Decisions needed from the owner

1. **Which areas to follow** for the daily Companies House intake: only the districts FSB's advisors cover, or the whole UK? Following the whole UK costs more storage and processing. Recommended: every customer's districts now, the whole UK later.
2. **Companies House keys:** who registers the free streaming key and the API key on the Companies House developer hub.
3. **Outcome wording** for advisors (step 1.7), and which outcomes count as a "good lead". Best agreed with FSB at the next meeting.
4. **Credit limit per advisor:** how much per month, and who may raise it (step 2.1).
5. **Experian and Market Location samples:** who asks for them, and under what licence (may we store, show and export the data?).
6. **Admin fee** on supplier costs passed on: what percentage, and whether it's shown on the invoice.
7. **Intent data:** FSB's choice of provider, or leave it out of year one.
8. **HMRC VAT check:** still worth it, once FSB knows it gives no email addresses?
9. **Regional managers:** which advisors belong to which region.
10. **FSB's advisor districts and Market Location file** (step 1.10): ask FSB for both at the next meeting.

## 6. What to correct with FSB at the next meeting

- **HMRC gives no email addresses** (P7). Its VAT check confirms a VAT number and the business's registered name and address. Nothing more.
- **"Companies registered in the last 30 days" depends on step 1.1** (P12). Until then the register stops at the one-off Companies House load.
- **Experian isn't connected yet** (P5). There's only a key form. The first step is a sample file and a quote.
- **On 4 January, outside BN, advisors will have Companies House data and the new-business feed.** Sole-trader coverage depends on step 1.10 and on FSB's Market Location file.
