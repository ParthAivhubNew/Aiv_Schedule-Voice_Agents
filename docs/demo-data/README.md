# Sample intent data and website visitors, for the FSB demo (2026-12-01)

**Everything in these files is made up.** None of the companies is real (checked against the 6.7 million companies on live on 2026-12-01: no exact name matches). Websites use the reserved `.example` domain, and every row says so in its Notes. No person is named. Show the files as "what this data looks like", never as real signals.

| File | What it shows | Rows |
|---|---|---|
| `sample-intent-data.csv` | **Intent data:** businesses reading about a topic across the web more than usual. "Intent score" runs from 0 to 100; 60 or more is a surge. "Surging since" and "Weeks surging" say how long it has lasted. | 18 |
| `sample-website-visitors.csv` | **Website visitors:** companies whose staff visited FSB's website, matched from their office internet address. Visits and pages in the last 30 days, minutes on the site, the pages they read, and how they arrived. Company level only. | 14 |

10 companies are in both files: researching a topic **and** reading FSB's pages about it. Those are the hottest leads, for example Prestonville Plumbing and Heating (HR advice, 6 visits) and Harbour Lane Bakery (insurance, 4 visits).

All the postcodes are in BN1–BN3, so `fsbuser` (limited to BN1–BN3) can import them too.

## Using them in the demo

1. Leads → Lists → **Import**, then pick the file. The columns match by themselves:
   - company name, website, postcode, town, industry and notes go to their own fields;
   - every intent and visit column is kept as "your own column".
2. Name the lists **"Sample: intent data (demo)"** and **"Sample: website visitors (demo)"**.
3. The extra columns show in the Lists table, and under **"From your file"** in a company's side panel. Sort or filter by Intent score or Visits.
4. Don't run Check & improve, Enrich or TPS on these rows. They aren't real companies, so the register and web checks would only say "not found".
5. Delete both lists after the demo.

## What it would be in the product

Plan 16, step 3.2:
- connect a provider FSB chooses, rather than build tracking ourselves;
- show "researching business insurance" or "visited your site" as a reason to get in touch now, next to New company and New director.

Website tracking needs a script on FSB's site and cookie consent (PECR).
