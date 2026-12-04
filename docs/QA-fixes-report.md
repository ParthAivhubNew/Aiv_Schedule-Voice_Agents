# QA fixes report

Written for: the boss, to see what was fixed from the QA list, how, and what is still open.

All changes below are made in the code and tested on the development machine. None is on the server yet. Status words: **Done** (fixed and tested), **Done, needs a check on the server** (fixed, but part of it can only be seen with live data), **Open** (not changed), **On hold** (deliberately left until just before FSB starts).

---

## Find Leads

| # | Issue | How to reproduce | What was done and how | Status |
|---|---|---|---|---|
| 5 | Default list leads with large organisations and charities, not SMEs | Open Find Leads with no search | Part of the earlier fix batch. Not re-checked in this round, so it needs confirming on the server. | To confirm |
| 6 | Searching "plumber" returns two charities | Search "plumber" | Cause found: charity exclusions are rules kept per organisation, and only the FSB demo organisation has them, so other organisations see charities. We decided not to add the rules to every organisation. FSB's own rules cover it. | No code change |
| 7 | Search placeholder and tooltip say it finds a company by name, but it also matches trade words | Hover the search box | Label, placeholder and tooltip now read "Company or trade" / "Search by company name or trade". Help text updated to match. | Done |
| 8 | Map shows "99 of 99" while the search has 755 results | Search "plumber" → Map | The map can now load every result (up to 1,000) and groups nearby pins into numbered circles. A key explains the colours and the numbers. Added the `leaflet.markercluster` library. | Done |
| 9 | Counts don't agree: Companies tab 755, People tab "133 people at 160 companies" | Search "plumber", compare the two tabs | People header now reads "N people on this page · X of Y companies have people on file", so it is clear it counts people on the page, not companies. | Done |
| 10 | Rename "Held" to "On file, reveal to see" with a one-click Reveal | Find Leads results | Dropped on your decision: the existing name "Reveal" was correct. Reverted. | Dropped |
| 11 | "Accounts overdue" badge on Southern Water (Greensand) | Open the company | The badge allows a 30-day grace period, ignores companies that file as a group, and no longer treats the confirmation-statement date as accounts. Same rule used in the search filter and the company page. | Done |

## Lists

| # | Issue | How to reproduce | What was done and how | Status |
|---|---|---|---|---|
| 3 | Google-sourced phone numbers and websites are stored and counted in lists | Lists → Google List | Google values are no longer kept; only the place ID is stored and the number is fetched live. Cleaning rows already stored is a separate step (a dry run first). | Done, repair of old rows pending |
| 12 | "Ready to email" is 0 on every list; the reason is cut off | Lists → Google List | The "Missing: …" line now wraps and lists every reason. New "Run register check (N)" button in the Missing bar: free, asks only the company register, runs only when pressed. When it finishes, the list reloads and Ready to email is recalculated. | Done, needs a check on the server |
| 14 | A phone number fragment shows through the Contact column when scrolling right | Lists → Google List → scroll right | Each scrolling cell is now its own layer, so nothing inside it can draw over the pinned Company column. The pinned column keeps a solid row colour. | Done, needs a check on the server |
| 13 | Header says "Lists 14" but the table says "1 to 10 of 15" | Lists | The "All companies" row no longer counts in the paging. It stays on top of every page as a summary row. | Done |

## My territory

| # | Issue | How to reproduce | What was done and how | Status |
|---|---|---|---|---|
| 24 | Admin can act on an advisor's leads | View an advisor's territory as admin | Admins and managers are now view-only on someone else's leads: the buttons are hidden and the server refuses the action (403). | Done, needs a check on the server |
| 26 | Duplicate entries: "Wrote yesterday" seven times | Open & HALT LIMITED | Buttons are disabled while an entry is saving, and the server ignores an identical entry within 60 seconds. Deleting the seven existing duplicates is saved for the pre-handover clean-up. | Done, clean-up pending |
| 27 | Out-of-date TPS check still allows calls | Open & HALT LIMITED | A call is blocked when the last TPS/CTPS check is more than 14 days old, until it is checked again. Checks only run when a person asks; there is no automatic screening. | Done, needs a check on the server |
| 29 | List opens in alphabetical order starting with "& HALT" | My territory | Sorted by fit score, then reason to contact now (new director, then new company), then name. Leading punctuation is ignored when sorting names. | Done, needs a check on the server |
| 32 | Filtering is slow: "Can email now" took about 15 seconds | My territory → Can email now | The worked-out list is kept and shown at once, even when a little old, while a fresh one is built quietly behind it. An action on one business updates only that business in the list. Rows on screen are still checked live. | Done, needs a check on the server |
| 30 | "89 new in your areas" is mostly freeholder, residents' and RTM companies | Open the banner | The banner leaves out companies with SIC 98000 or with "freehold", "residents", "management company" or the whole word "RTM" in the name. | Done, needs a check on the server |
| 31 | Email reason missing on rows | My territory rows | The row line now shows the reason for both Call and Email, for example "Call: No phone number yet · Email: No email address yet". | Done |

## Team activity

| # | Issue | How to reproduce | What was done and how | Status |
|---|---|---|---|---|
| 25 | Team totals ignore logged activity | Team activity → This month → FSB MA1 | Totals now count the same logged activity as the advisor's own page. | Done |
| 33 | "Last active" is unclear; all advisors flagged "May need support" | Team activity | Column renamed "Last signed in". Advisors who have just been set up get a "New" badge and are not flagged. | Done |

## Email campaigns

| # | Issue | How to reproduce | What was done and how | Status |
|---|---|---|---|---|
| 16 | Top cards don't match the table | Email campaigns | Cards are now added up from the same campaigns the table shows, with a caption saying what they include. | Done |
| 17 | "Finished, 100% done" with 0 sent | Email campaigns | A campaign that ended with nothing sent shows "Stopped · nothing sent" (people in it) or "Ended · nobody to send to" (nobody in it), with "No emails were sent" instead of 100%. | Done |
| 18 | A draft shows "0% done" and "Next: 7 in progress" | A draft campaign | Drafts with people in them show "Not started". | Done |
| 19 | Status says "Needs approval" in the list and "Running" on the campaign page | Open the first campaign | One status in both places, for example "Running — 5 waiting for approval". The "Sending" label is now "Running" everywhere. | Done |

## Email Center

| # | Issue | How to reproduce | What was done and how | Status |
|---|---|---|---|---|
| 21 | "Bounced: No sends yet" while the inbox holds bounce messages | Email Center | Relabelled "Campaign bounces", with a hover note that it counts campaign emails only. Counting bounce messages from other mail would need new backend work. | Done (relabelled) |
| 22 | Mailbox 127, Inbox 7, "17 conversations": unclear what each number means | Email Center | The mailbox number counted warm-up mail and the Inbox number did not. Both now use the same rule. The mailbox row reads "N unread", with hover notes on the Inbox badge and the conversations count. | Done, needs a check on the server |
| 23 | Test messages in the demo mailbox | Email Center | Kept for the pre-handover clean-up. | On hold |

## Test data in FSB's workspace

| # | Issue | How to reproduce | What was done and how | Status |
|---|---|---|---|---|
| 28 | Test advisors ("qwerty") and test entries on Apollo's Path Ltd | Advisor picker | Nothing touched. To be cleared just before FSB uses the workspace. | On hold |

---

## Also fixed

| Issue | What was done | Status |
|---|---|---|
| Company page Summary tab showed "Request failed with status 500" (introduced by the overdue-badge change) | A duplicate import in the company page code made the overdue check crash. Removed it and added a test that finds this kind of mistake across the backend services. | Done |

## Not being done

| # | Decision |
|---|---|
| 15 | Skipped |
| 20 | Skipped (campaign page heading "5 get email") |
| 34 | Skipped |

---

## Release 3: Better leads for advisors

| # | Item | Status |
|---|---|---|
| 5 | Rank by the Company profile; leave out charities, public bodies, PLCs and large companies by default | To confirm |
| 6 | Apply the charity exclusion to search results | No code change (see above) |
| 10 | Replace "Held" with "On file, reveal to see" and add a one-click Reveal | Dropped |
| 11 | Check the "Accounts overdue" badge logic | Done |
| 29 | Sort by fit, then reason to contact now; ignore leading punctuation in names | Done |
| 30 | Leave freeholder, residents' association, RTM and management companies out of "new in your areas" | Done |
| 31 | Show why Email is blocked as well as Call | Done |
| 12 | Show the full "Needs attention" reason, add "Run register check", update Ready to contact afterwards | Done |

## Every number, 1 to 34

| # | Status |
|---|---|
| 1, 4 | Done (confirmed earlier; detail not in this report) |
| 2 | Waiting on a decision: the system-email and no-reply mailbox split |
| 3 | Done in code; cleaning old stored Google values pending |
| 5 | To confirm |
| 6 | No code change (FSB's own exclusion rules cover it) |
| 7, 8, 9 | Done |
| 10 | Dropped |
| 11, 12, 13, 14 | Done |
| 15 | Skipped |
| 16, 17, 18, 19 | Done |
| 20 | Skipped |
| 21, 22 | Done |
| 23 | On hold until just before FSB |
| 24, 25, 26, 27 | Done (26: existing duplicates still to be deleted before handover) |
| 28 | On hold until just before FSB |
| 29, 30, 31, 32, 33 | Done |
| 34 | Skipped |

**Open items:** #2 (decision), #5 (confirm), #3 (clean old stored values), #23, #28 and the #26 duplicates (before handover).

Releases 1 and 2 are not covered in this report.
