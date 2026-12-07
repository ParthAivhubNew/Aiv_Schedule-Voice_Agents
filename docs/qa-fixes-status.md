# QA fixes: status, how each was resolved, how to test

Status as of 2026-12-05. All changes are in the working tree and not yet deployed. Items marked "server step" need a command or SQL run on the server after deploy. Nothing here has been checked in a browser against the live server.

## Resolved in code

| # | Module | What was wrong | How it was resolved | How to test |
|---|--------|----------------|---------------------|-------------|
| 1 | Email campaigns | Campaigns named with the AI prompt ("introduce myself as Hemant Mehta…") | `tidy_name` in `services/journeys.py` now turns prompt-style names (5+ words starting with introduce, invite, thank, follow, etc.) into a short title, e.g. "Introduction · Hemant Mehta". Prompts like "Draft a concise B2B introduction email…" become "B2B introduction email to these pros". The TEST campaign was set to paused/renamed with SQL (server step: confirm status). | Create a campaign from the prompt "introduce myself as Hemant Mehta who is Membership advisor for…". The name should be short, not the prompt. Test: `test_an_introduce_myself_prompt_becomes_a_short_title`. |
| 3 | Lists | Google-sourced phones/websites counted in Lists summary | The Google check finding carries no value (`company_check.py`); the UI shows "Open the company to see it". Only the Google place ID is stored; values are fetched live and never exported. Server step: re-run the clean-up SQL for rows written by the old code, and check `lead_accounts`, `company_contact_points`, `business_records.raw_data`. | Run a check on a company with no website. The Lists summary must show no "Google" count for phones or websites. Database query: no phone/website with source "Google" in the tables above. |
| 5 | Find Leads | Fit column not in fit order; large organisations and charities at the top | Fit sort is applied on the server over all results (`business_records.py`, `_policy_pass`; page re-sort in `api/lead_accounts.py`, `_fit_in_order`). The default list now puts complete commercial companies first (excludes large, PLC, guarantee, charity). New rule kind `size_band` in `services/org_rules.py` (large, small, micro, dormant, unknown). Charity rule matches register spellings. Server step: insert the exclusion rules for each organisation after the migration `2026_12_23_size_band_rule`. | Open Find Leads with no search, and search "plumber". The Fit column must run high to low, with no large organisations, charities or PLCs at the top. |
| 12 | Check companies | "Ready to email" 0 everywhere | The register-only check now always forces the live Companies House check (`CheckCompanies.jsx`). Test: `checkRun.test.jsx`. | Run "Run register check" on a list. Ready to email should rise above 0 for companies found on the register. |
| 25 | Team activity | Totals 0 while the drill-down shows entries | Totals count only what each advisor logged themselves in the period. An advisor's own list also shows others' entries at any time. A note under the totals now says so (`TeamActivity.jsx`). | Compare an advisor's totals with the drill-down. The note explains the difference. |
| 26 | My territory | Same entry seven times | A 60-second duplicate guard exists (`DUPLICATE_SECONDS` in `services/territory.py`). Server step: preview and soft-delete SQL for the existing duplicates. | Tap "Wrote" twice within 60 seconds on one company. Only one entry is saved. |
| 29 | My territory | Sorted by name, digits first | Sorted by fit score (highest first), then reason to contact now. Tooltips on activity filters now read "logged on the business, by anyone, at any time" (`territoryLogic.js`). | Open My territory. The first rows have the highest fit scores. |
| 36 | Lists | One number shows "TPS clear" and "TPS not checked" | One status per number, from the latest check. If the shown number is unchecked: "TPS not checked". Other unchecked numbers: "N other number(s) not checked" (`AccountsView.jsx`). | Open a list with a company that has several numbers. A number never shows both labels. |
| 37 | Email Center | OTP / verification emails sent repeatedly to one address | The limit of 3 emails per hour per recipient address now sits inside `_send_verification` (`api/signup.py`), so sign-up, resend and the partner API all share it. Existing limits: 5 per hour per visitor address, 5 sign-ups per hour and 20 per day per visitor address, a hard stop of 100 sign-ups per hour platform-wide, and an alert at 30. Counters are in memory: they reset on restart and are not shared across workers. | Ask for a verification email for one address 4 times within an hour. The fourth send is suppressed and the response is unchanged. |

## Earlier items (checked as already fixed in commit 1849a7a)

7, 8, 9, 13, 14, 15, 16, 17, 18 and 27 were reported done earlier. #10 was changed and then reverted at the product owner's request. #6 and #11 are covered by the exclusion rules and the default list in #5.

## Not addressed in code

| # | Module | Status |
|---|--------|--------|
| 2 | Email Center | The subject "Your OTP Code for Verification" does not exist in this codebase, and the app sends no one-time codes by email (staff two-factor uses an authenticator app). Another system is sending them through hello@aivhub.com. To trace it, check the original headers of a bounced message. Our own platform emails already use a separate platform mailbox (owner portal or `SYSTEM_MAIL_*`); to make it no-reply, point it at a transactional service (SES, Postmark, SendGrid) with a sender like `no-reply@aivhub.com`. Resend limiting for our own emails is covered by #37. |
| 4 | Email Center | DKIM "Skipped". A DNS setup step on the sending domain, not a code change. |
| 28 | My territory, Lists, Email campaigns | Test-data clean-up in the FSB workspace. Waiting for the list of entries. |
| 35 | Email Center | The AIVHUB mailbox connected in the FSB workspace. Needs disconnecting. |

## Sign-up and sign-in review (2026-12-05)

Tests run on Postgres: 46 of 48 passed across `test_signup`, `test_signup_guard`, `test_auth`, `test_login_ambiguity` and `test_campaign_test_guard`. The 2 failures (`signup-config`) came from real Firebase keys in the local `.env`, not from the product. With the `FIREBASE_*` variables blanked they pass. New test: `test_every_verification_email_to_one_address_shares_one_hourly_cap` (3 sends an hour per address, other addresses unaffected).

In place: per-visitor and platform-wide sign-up limits, a signed form token against bots, a throwaway-email block, unverified accounts that cannot sign in, single-use signed verification and reset links, a 15-minute sign-in lockout, forced password change for admin-created users, and password change that needs the current password.

Known limits: the rate limits are held in memory (they reset on restart; fine for one backend process). The invite flow was covered only by the existing tests, and was not checked end to end on a live server. The real mail path was not tested.

## New feature: automated list pipeline (2026-12-07)

Not a QA fix: a feature added at the product owner's request. Full description and test steps: [pipeline-automation-plan.md](pipeline-automation-plan.md). In short: the AI chat and the Workflows screen can now run check, then enrich, then "ready for a campaign" on a list. Every step that costs credits shows a price popup first; Approve runs it, Stop here ends the plan; automated steps stay inside an admin-set daily credit limit; a campaign is never started automatically.

## Notes for the tester

- Python tests need Postgres: set `TEST_DATABASE_URL` to a throwaway database (it is wiped). Frontend tests run with `vitest`. #1 and #5 backend tests were not run; #37 has a passing test.
- Data sources now show two Companies House cards: the bulk file and the API (directors and owners). The API count appears after the next daily stats refresh.
