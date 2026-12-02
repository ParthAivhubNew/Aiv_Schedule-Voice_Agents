# FSB demo video: script and shot list

Length: about 9 minutes. The video follows the order of FSB's own five asks, so it can be played before the live session or used as a backup if the live demo fails.
It's recorded on outreach.aivhub.com, using fsbuser for an advisor's view and fsbadmin for an FSB administrator's view.
Numbers are from live on 2026-11-29. Check them again on the day you record.

| # | Scene | Signed in as | Length |
|---|---|---|---|
| 1 | Opening | None (title card) | 0:20 |
| 2 | An advisor's territory | fsbuser | 2:00 |
| 3 | Prioritising and saving a list | fsbuser | 1:30 |
| 4 | Adding a dataset with sole traders | fsbadmin | 1:45 |
| 5 | Combined, governed, attributed | fsbuser / fsbadmin | 1:30 |
| 6 | View versus export and write-back | fsbuser / fsbadmin | 1:15 |
| 7 | Today versus development, and costs | None (summary card) | 0:45 |

---

## 1. Opening (title card)

**On screen:** "Outreach LeadFlow for FSB Membership Advisors". Under it, the five asks as a short list.

**Narration:**
> This is Outreach LeadFlow, set up for FSB. In the next nine minutes we follow a Membership Advisor through their own territory. Then we show how a new dataset with sole traders joins the platform, how every value is governed and attributed, what an advisor can export, and what's ready today.

## 2. An advisor's territory (ask 1)

**Signed in as:** fsbuser, whose territory is BN1, BN2 and BN3.

**Shots:**
1. Home, then Find Leads.
2. Open the filters. The area is already limited to BN1–BN3, and the advisor can't widen it.
3. Switch to the Map view. Draw an area around central Brighton, and the results update.
4. Open one company. Show the company card: trade, size, address, register number and "Details from".

**On-screen caption:** "An advisor only ever sees their own territory."

**Narration:**
> Every advisor gets their own postcode districts. This advisor covers Brighton and Hove, BN1 to BN3. Search, the map and lists all stay inside that area, so two advisors never work the same patch by accident. Existing FSB members are already hidden, so every result is a prospect.

## 3. Prioritising and saving a list (ask 1)

**Shots:**
1. Sort by fit. Point to the fit tiers.
2. Filter by trade, for example cafés and restaurants.
3. Select a dozen and save them as "Brighton cafés, December".
4. Open the list. Show call screening (TPS/CTPS) on the phone numbers.

**On-screen caption:** "Ranked by fit to FSB's ideal member. Calls are screened against TPS."

**Narration:**
> Results are ranked by how closely each business matches FSB's ideal member, so the advisor starts at the top. They can save a working list in a couple of clicks. Phone numbers are screened against the Telephone Preference Service before anyone calls.

## 4. Adding a dataset with sole traders (ask 2)

**Signed in as:** fsbadmin.

**Shots:**
1. Find Leads with "Sole trader" ticked. Before the keep rule this showed **0** results, because FSB's rule "Companies House companies only" hides every business without a company number.
2. Administration > Exclusions. Point to the row "Sole traders on an official register" and its plain-English meaning.
3. Back in Find Leads, choose Sole trader, then Found on: "Data protection register (ICO)". This gives **5,972** results across Brighton (BN). Choosing "Sole trader" from any register gives **13,497**.
4. Open one ICO sole trader. The number reads "ICO reg. …".

**On-screen caption:** "A new dataset needs no code. FSB decides who its advisors see."

**Narration:**
> FSB told us its core dataset doesn't cover sole traders. Here, the ICO register of fee payers has been added. It's a public register that lists many self-employed businesses. Adding it took no code: it's loaded through the same pipeline as Companies House. Where an ICO entry is a limited company, it joins that company's record instead of creating a duplicate. FSB's administrator then decides whether advisors see sole traders, with one rule. Turned on, it adds almost six thousand registered sole traders in the Brighton area alone. A licensed dataset FSB already holds would join the same way.

## 5. Combined, governed, attributed (ask 3)

**Shots:**
1. A company that is in both Companies House and ICO. "Details from" shows each value's source.
2. Administration > Exclusions. Show the history of who changed which rule, and when.
3. Optional: the diagram "How sources combine" from the demo plan, as a still.

**On-screen caption:** "One record per business. Every value says where it came from."

**Narration:**
> When two sources describe the same business, they're combined into one record. Every phone number, email and website shows where it came from. FSB's rules sit on top of every source, so a new dataset is governed from day one, and every rule change is recorded with who made it and when.

## 6. View versus export and write-back (ask 4)

**Shots:**
1. Export the saved list. Point out that values marked view-only are left out of the file.
2. Data access (fsbadmin): export is switched on or off for each person.
3. The member file round trip: FSB's Salesforce member file comes in, and a monthly update file goes out.

**On-screen caption:** "Licensed data stays inside the platform unless its terms allow export."

**Narration:**
> Advisors can see and use everything in their territory. What leaves the platform is controlled. Values from licensed sources are view-only unless their terms allow export, and the administrator can switch export off for any advisor. Membership comes in from Salesforce as a file and goes back as an update file. A live Salesforce connection would be the next step.

## 7. Today versus development, and costs (summary card)

**On screen:** three columns.

| Available today | Configuration only | Needs development |
|---|---|---|
| Territories, search, map, fit tiers, lists | Load further public registers | Feeds from FSB's licensed data suppliers |
| Sole traders from official registers | FSB's own supplier keys | Live Salesforce sync |
| Per-value sources and rule history | Postcode file updates | Licence terms set from a screen |
| Export controls and member suppression | | Pricing for licensed data passed on |

**Narration:**
> Most of what FSB asked about is working today, and you've just seen it. Adding FSB's licensed data suppliers and a live Salesforce sync are the development items. On cost: every supplier call is recorded, and FSB can use its own supplier contracts, so licensed data is billed to FSB directly. We'll walk through the commercial options in the session.

---

## Clips recorded on live, 2026-11-29

GIFs in the presenter's Chrome Downloads folder (no sound; narrate from the scenes above):

| Scene | File |
|---|---|
| 2 | `fsb-demo-scene2-advisor-territory-map.gif`: fsbuser, "limited to BN1, BN2, BN3", 28,398 companies, a 1-mile map search round BN1 1AA |
| 3 | `fsb-demo-scene3-list-tps-sources.gif`: cafés filter, three saved to "Brighton cafes, December", TPS clear, "Where your data comes from" |
| 4 | `fsb-demo-scene4-sole-traders-ico.gif`: fsbadmin, BN + Sole trader + ICO = 5,972, the keep rule in Exclusions |
| 5 | `fsb-demo-scene5-one-record-many-sources.gif`: Aquila Jewellery Ltd, register details and director |
| 6a | `fsb-demo-scene6a-data-access-territory.gif`: Data access, fsbuser's BN1–BN3 and the export switch |
| 6b | `fsb-demo-scene6b-export-dialog.gif`: the export dialog (nothing downloaded) |

Found while recording (fix or plan around before Tuesday):
- Searches on live take 15–25 seconds on the first load.
- No ideal customer is set, so there are no fit scores. Scene 3 shows filters instead of fit tiers.
- The export dialog doesn't say that view-only values are left out, so the narration in scene 6 claims more than the screen shows.
- "Recent changes" in Exclusions doesn't list the keep rule, because the setup script filed its entry under another organisation.
- The Lists page shows a yellow note, "Some of what you searched for is outside the areas you have access to", that FSB may ask about.
- One saved café shows an NHS email address (wellbn.info@nhs.net): bad scraped data on show.
- Companies House shows "Updates paused" in "Where your data comes from".

## Before recording, and 10–15 minutes before the live demo

- Warm the cache, so the first search doesn't take 15–25 seconds (read-only, about 15 seconds in total):
  ```bash
  docker cp /opt/flow-new/backend/scripts/warm_search.py aivhub_backend:/tmp/warm_search.py && docker exec -w /app -e PYTHONPATH=/app aivhub_backend python /tmp/warm_search.py org_fsb_demo BN BN1,BN2,BN3
  ```
  Each line should say about 2 seconds. On 2026-11-29: BN 2.6 s, BN1–BN3 2.1 s, BN sole traders on the ICO register 2.3 s.

- Check that the live numbers still match: 5,972 for Sole trader + ICO, and 13,497 for Sole trader from any register.
- Avoid ICO rows that aren't businesses, such as societies and trusts, in the shots. Filter by trade first, or scroll past them.
- Use a 1920×1080 window with the browser zoom at 100%.
- Don't show real email addresses or phone numbers in close-up for longer than needed.
- Remove the saved list "Brighton cafés, December" after recording, or keep it as the example for the live session.
