# 17. Advisor activity recording, the regional manager view, the legal contact rules, and the Enrich window's sources (2026-12-02)

## Status

- **Written 2026-12-02**.
- **2026-12-02: workstreams A, B, C and D1–D3 merged into `main`** with the owner's go-ahead (branches `feat/enrich-sources`, `fix/pecr-text-linkedin`, `feat/advisor-activity`, `feat/regional-manager`). Not pushed, and live not restarted: the next restart of the live backend runs migrations `2026_12_22_advisor_activity_outcomes`, `2026_12_23_advisor_permission_email`, `2026_12_24_advisor_soft_opt_in` and `2026_12_23_regional_manager`. Still to do now that C is in: D2's explicit check in `api/territory.py` (see D2), D4, and the FSB `fsbmanager` user (ask the owner first). Not started yet, by the owner's choice: E (logging with no signal) and F (Salesforce; waits on FSB's sandbox and field names).
- **2026-12-02 (later): D2's check and D4 built on branch `feat/regional-manager-d4`, not merged.** D2: every territory write route refuses a write outside your own territory unless you are an administrator (`api/territory.py` `_write_guard`, also on C7's PATCH/DELETE). D4: a regional manager opens an advisor's list from Team activity (click the name), view only, with the activity filters (Contacted, Visited, Called, Wrote, Email permission, Interested, Not contacted, Calls to check) counted over the whole territory; `GET /territory/people` gives a manager their advisors; each open is audited as `territory.viewed`. Not built: D4's sort by last contact or fit. Also on the branch: "New in your areas" shows 5 rows by default (5 added to the page sizes). Tests run for the changed files only (owner's choice): all pass. Already failing on `main` and not touched here: `tests/test_check_data_sources.py` expects a `companies_house` card that has never existed (Companies House's card is `ds_companies_house`, listed under Our records; the Enrich window works), and `src/tokens.test.js`'s colour ratchet (CheckCompanies, FindLeadsParts, AccessNotice, MailView, ConnectorLogos, accountsLogic, SidebarAccountBadge). The `fsbmanager` user was made on live earlier the same day.
- **2026-12-02: demo Team activity on live** for FSB's three advisors (60 activities, 8 email permissions on limited companies only), at the owner's request. Remove with `DELETE FROM business_activities WHERE id LIKE 'act_demo_%'; DELETE FROM contact_permissions WHERE id LIKE 'perm_demo_%';` in `org_fsb_demo`.
- **2026-12-02: workstream A built on branch `feat/enrich-sources`.** A1: the Enrich window names each source as Data sources does (Google Places (key), Tavily (search key), Apollo (key), TPS & CTPS screening), matching on source ids, not names. A2: "Ask again even where we already have the details" chips (off by default, only for ticked sources that can be skipped); `POST /leads/checks` and `/estimate` take `force`; forced asks override the records-recent, already-known, email-on-file, researched-before and checked-recently skips, are marked "Asked again, as you chose" in the trail, and a skipped trail line offers "Run again with this source". Google's "permanently closed" is now only a reason line, never the Ended verdict.
- **2026-12-02: workstream C, steps C1–C10, built on branch `feat/advisor-activity`.** Outcomes on every logged contact and the lead status worked out from them (C1); Call, Visit, Letter and Note on every row with the one-screen outcome sheet (C2); Follow-ups due (C3); "contacted recently by another advisor" (C4); the email address a sole trader gives (C5); a call against the TPS/CTPS rules kept and flagged, never refused, with a "Calls to check" tile for admins (C6); change or delete your own entry within 24 hours, with versions kept (C7); the soft opt-in for sole traders (C8); an advisor's own activity CSV (C9); "What's recorded and who sees it" (C10, wording in `PRIVACY_NOTE` for FSB to approve). Not built: the optional daily follow-ups notification (C3). Open for FSB: which records qualify for a bulk soft opt-in import (C8).
- **2026-12-02: workstream D, steps D1–D3, built on branch `feat/regional-manager`.** The "Regional manager" role (Leads view only; the migration `2026_12_23_regional_manager` gives it to every existing organisation once), `operator_data_scope.manager_id` with a picker in Administration → Data access, the view-only guard `team_activity.write_guard` with an API test that every territory write from the role returns 403 (wiring it into `api/territory.py` waits for C: see D2), and the Team activity page with its CSV (`/team/activity`, `/team/activity.csv`). A regional manager lands on Team activity and sees nothing else in Leads. The interested, joined, follow-up and flagged-call figures read C1's columns, so they show 0 until C is merged (tested against C's columns). Not done: D4 (needs C), and the FSB `fsbmanager` user (created on live only after the merge, with the owner's go-ahead and email address).
- **Sources:**
  - the developer note "Advisor activity recording and regional manager view" (2 Dec 2026),
  - prototype boards 6 ("My territory v2") and 7 ("Advisor: recording visits and calls") in *Outreach LeadFlow – campaign builder and workflows prototype 3*,
  - the owner's answers on 2 Dec (section 2),
  - the owner's request about the Enrich window (workstream A).
- **Builds on:** plan 16 (`16-fsb-requirements-gap-and-plan.md`). Workstream C replaces the recording half of plan 16 step 1.7, and workstream D covers plan 16 decision 9.
- **Deadline:** FSB advisors go live on **4 January 2027**. Section 9 sets out what goes in before then.
- **The plan is split into workstreams** so that several sessions can work at once. Each workstream lists the files it owns. Two sessions must never edit the same files at the same time (section 8).
- **2026-12-02, workstream B closed: the app sends no text (SMS) and no LinkedIn or social direct message to a business.** Checked on `main` at `ac67f57` (branch `fix/pecr-text-linkedin`):
  - **SMS:** nothing sends one. Telnyx's messaging profile is used only for WhatsApp and for WhatsApp's own sign-up code (`api/telnyx_numbers.py` `messaging_webhook`). Voice missions store `"sms"` as a row channel and in `no_answer_fallbacks` (`api/missions.py`, `models.Mission`), but no code acts on either.
  - **LinkedIn and other social networks:** the app only publishes posts, comments under the company's own posts and reads comments (`services/social_publisher.py`, `social_engagement.py`, `social_metrics.py`). No code calls a messaging API.
  - **Journeys:** `linkedin_task` and `social_task` steps make a task for a person. Nothing is sent.
  - **Open, for the owner (not changed):**
    1. **WhatsApp is sent**, and under PECR a WhatsApp marketing message counts as electronic mail, like a text. Every send goes through `services/whatsapp.py` `send()`. Starting a new conversation with any number (`api/whatsapp_inbox.py` `start()`, and `POST /v1/whatsapp/threads` in `public_api/whatsapp.py`) applies no business-type or consent rule. Replies inside WhatsApp's 24-hour window answer someone who wrote first, and the meeting confirmations (`api/schedule.py` → `services/whatsapp_notify.py`) follow a booking. So neither of those is marketing. Should a first WhatsApp message follow the email row? It is keyed by phone number, not by a business, so it would first need a link from the number to a business.
    2. **Sole traders are pointed at LinkedIn.** A sole trader who can't be emailed is routed to "Reach {who} on LinkedIn" (`services/journeys.py` `other_channel`, `services/eligibility.py` `OTHER_CHANNELS`, the `send_readiness.py` docstring). If the person then sends a LinkedIn message, the table needs consent for it, as for email. The task's wording could say "look at their profile, don't message without consent", or `other_channel` could stop picking LinkedIn for a sole trader with no consent.

## 1. Rules for every session that picks this up (read first)

1. **Don't edit `/opt/flow` itself.** The live backend (`aivhub_backend`) bind-mounts `/opt/flow/backend` and runs whatever is checked out there on its next restart, migrations included. Work in a git worktree cut from `main`, under `/opt/flow/.worktrees/<name>` (already excluded in `.git/info/exclude`), on a branch named after the workstream, for example `feat/enrich-force-source`.
2. **Never merge into `main`, push, or restart live without the owner's say-so,** given for that merge. An approval covers one merge only.
3. **Commit one task at a time**, so a failure found later can be traced to one commit.
4. **Tests:**
   - After each task, run only the tests for the files you changed plus the new tests (1–3 files).
   - Run the full backend and frontend suite once, at the end of the workstream, split across several throwaway Postgres containers. Never run two test containers against the same test database.
   - The exact commands are in `docs/plans/NEXT-SESSION.md` (also `/opt/flow-new/docs/plans/NEXT-SESSION.md`).
5. **Database changes** go through the runtime migrations in `backend/app/core/migrations.py`, following the existing pattern. Live runs them on restart. Every new table needs `org_id` with `server_default=FetchedValue()`, like the other tenant tables, so row-level security applies.
6. **A new outbound integration** (Salesforce, workstream F) must be classified in `backend/app/core/test_copy.py` `decide()`, or the test copy refuses it.
7. **Google values** (phone, website, anything from Google Places):
   - are never stored, exported, or sent to Salesforce;
   - are shown live with Google's name;
   - keep that rule in every new export and sync.
8. **Writing style for user-facing text:** plain British English and short sentences, matching the screens already there.

## 2. Decisions the owner made on 2 December

| # | Question | Decision |
|---|---|---|
| D1 | Admins can log activity, record permission and mark do-not-contact inside an advisor's territory (the `for` parameter on the POST routes in `backend/app/api/territory.py`). The note says that should return 403. | **Leave it as it is for now.** Admins keep that ability. Only the new **Regional manager** role is view-only. |
| D2 | The outcome wording differs between the note and plan 16 step 1.7. | **Use the note's list, plus "Wrong number" and "Ceased trading"** (section 5, C1). These two are needed for the "3 good leads in 10" figure promised to FSB. |
| D3 | The note says to reject a call log for a number on TPS/CTPS. | **Keep the log and flag it** for the admin. Never lose a record of a call that happened. |
| D4 | Regional managers don't exist. | **Create a new role, "Regional manager", and a user with it in FSB's organisation** (`org_fsb_demo`) (workstream D). |
| D5 | There's nowhere to keep the email address a sole trader gives at the door. | **Add a place for it** (C5). It's the business's own data, so it may be exported and sent to Salesforce. |
| D6 | The "May need support" badge and the privacy note for advisors. | **FSB approves the wording** before go-live. Build them as specified, with the wording easy to change. |

## 3. The legal contact rules (confirmed by the owner, 2 December)

|  | Limited company / LLP | Sole trader / most partnerships |
|---|---|---|
| Visit | Yes | Yes |
| Letter | Yes | Yes |
| Phone call | Yes, unless on CTPS | Yes, unless on TPS |
| Email, text or LinkedIn message | Yes, with an unsubscribe link | Only with consent, or the "soft opt-in" (existing customers, similar service) |

**What `backend/app/services/contact_rules.py` does today (checked 2 Dec):**
- **Visit, post, call and email already follow this table.**
  - A sole trader or partnership is also blocked when the number is on CTPS. That is stricter than the table and safe.
  - A recorded call permission overrides TPS.
  - A Scottish partnership counts as corporate (`pecr_corporate`), which is what "most partnerships" means.
  - An unknown type gets the sole-trader rules.
- **Gaps** (workstream B):
  1. **Text (SMS) and LinkedIn messages** aren't covered by this rule anywhere. They must follow the email row.
  2. **The soft opt-in isn't modelled.** A sole trader who is an existing or lapsed customer, or who enquired about a similar service, may be emailed without separate consent, as long as every message offers an opt-out.

## 4. Workstream A: the Enrich window (Check & improve / Enrich contact)

Independent of everything else. One session. Branch `feat/enrich-sources`.

**Files it owns:**
- `backend/app/services/connector_catalog.py` (`enrich_sources` only)
- `backend/app/services/company_check_job.py`
- `backend/app/services/company_check.py` (`check_row`)
- `backend/app/api/lead_checks.py`
- `frontend/src/plugins/leadgen/CheckCompanies.jsx`
- tests: `test_check_sources.py`, `test_check_data_sources.py`, `test_company_check.py`, and the CheckCompanies frontend tests

### A1. Use each source's name exactly as the Data sources screen shows it. Size: S

**What happens today.** The window renames sources on the server (`connector_catalog.enrich_sources`, around line 463). The Data sources screen (`ConnectorsView.jsx`, from `GET /leadgen/connectors`) shows the catalogue name as it is. Names returned on live for FSB on 2 Dec:

| Source id | Data sources screen | Enrich window today |
|---|---|---|
| `key_google_places` | **Google Places (key)** | Google Places |
| `key_tavily` | **Tavily (search key)** | Tavily |
| `key_apollo` | **Apollo (key)** | Apollo |
| `provero_tps` | **TPS & CTPS screening** | TPS and CTPS screening |
| `telnyx_lookup` | Phone number check | Phone number check (same) |
| registers (`ds_*`) | same | same |
| e-mail finders (Icypeas, Hunter, Findymail, BetterContact, LeadMagic) | one card, "E-mail finder (verified)" | listed one by one by provider name |

**"Google Workspace":** the owner saw this name in the window. It appears nowhere in the enrich code or in the live API's answer for FSB (checked 2 Dec). It only appears in mailbox settings (`OutreachViews.jsx`, `PlatformMailbox.jsx`, `CalcomAdminModal.jsx`). If it still shows after A1, ask the owner for a screenshot of where it appears.

**Do:**
1. In `enrich_sources`, drop the name overrides: use `row(by_id["key_google_places"])`, `row(by_id["key_tavily"])`, `row(apollo)`, `row(by_id["telnyx_lookup"])` and `row(by_id["provero_tps"])` with no second argument. Each chip then carries the catalogue name.
   - Keep the individual finders' provider names. They have no card of their own on Data sources, and the owner asked for them to be listed one by one (2026-12-01).
2. In `company_check_job.run_sources`, name the running sources from the same catalogue names, not fixed strings: "Web search (Google)" → the Google Places name, "TPS and CTPS screening" → the TPS name.
   - Simplest approach: pass the `enrich_sources` result, or a `{id: name}` map, into `run_sources`.
3. In `CheckCompanies.jsx`, find every place that matches on a display name and make it match on the source **id** instead:
   - `SourceLogo`: `s.name === "Apollo"`
   - `trailLines`: `nm !== title`
   - `TRAIL_STEPS` titles, such as "TPS and CTPS screening"
   - `sourceBits`
4. **Don't change** the `source` strings stored on finds (`"Google Places"` in `company_check.py` line ~643, `_SOURCE_WORDS` in `company_check_job.py`). They're kept on records, and the Google no-export rule may key on them. Only the window's labels change.
5. Tests:
   - A backend test that every `enrich_sources` id present in the catalogue carries the catalogue's name.
   - A frontend test that the chips show "Google Places (key)" and that the Apollo logo still shows.

### A2. Let the person force a chosen source to run again. Size: M

**What happens today.** A ticked source can be skipped for a company. The reasons appear in the trail as `TRAIL_WHY` in `CheckCompanies.jsx`:

| Source | Skipped when | Trail reason | Code |
|---|---|---|---|
| Companies House (live register) | our copy is strong and recent | `records_recent` | `company_check.check_row`, "B. the register" |
| **Google Places (key)** | **our records or the register already know the company**, so Google is never asked for a known company and its phone or website is never found | `already_known` | `check_row`, "D. deep web search" |
| e-mail finders | the email on file already matches the contact | `email_on_file` | `check_row`, "E. contact email finder" |
| Tavily (web research) | the company was researched before, unless `include_web_all` | `researched_before` | `company_check_job._run` (`web_all`) |
| TPS & CTPS screening | the number was screened in the last 28 days | `checked_recently` | `company_check_job._screen_numbers` |

**Do:**
1. **API.** In `api/lead_checks.py`, add `force: Optional[List[str]] = None` to `CheckIn`: the source ids to ask even where the run would skip them. Pass it through `job.estimate` and `job.start`, and keep it in `doc["options"]["force"]`.
2. **Map ids to steps** in `company_check_job`, beside `apply_selection`. A forced source must also be ticked; ignore it otherwise.
   - `ds_companies_house` / `companies_house` → `register`
   - `key_google_places` → `deep`
   - `key_tavily` → `research` (the run behaves as `web_all`)
   - any finder id or `key_apollo` → `finder`
   - `provero_tps` → `screening`
3. **Context.** Add `force: set` to the `cc.Context` built in `_run`.
4. **`check_row`:**
   - register: ask when `"register" in ctx.force`, even if `settled_by_store`;
   - deep: ask when `"deep" in ctx.force`, even if `known` (still never while the register answer is `pending`);
   - finder: ask when `"finder" in ctx.force`, even if the email on file matches;
   - `_run`: research when forced, as `web_all` does;
   - `_screen_numbers`: re-screen recently screened numbers when forced. This is charged, so the estimate must count them.
5. **Trail.** A forced step records `"forced": True`. After the run the line reads "Asked again, as you chose", and `tally_trail` counts forced asks.
6. **Verdict safety.** With Google forced for a company the register knows, `decide(ev)` must not let a Google answer override the register:
   - "permanently closed" on Google while the register says active becomes a reason line, not the "Ended" verdict;
   - write a test for it;
   - keep stripping Google's details after the verdict (line ~716).
7. **Cost.**
   - `estimate` already counts every row for `deep` and every row with a contact for `email`. Keep that.
   - When research is forced, `web_rows` = every row.
   - When screening is forced, count every UK number, including recently screened ones.
   - The window shows the new "Up to N credits" before Start, and only finds are charged, as now.
8. **The window (`CheckDialog`).**
   - Under the source rows, add a line: **"Ask again even where we already have the details:"**, followed by a toggle chip for each ticked source that can be skipped (the ones in the table above). Use the same names as A1.
   - Off by default.
   - Hover text names the skip it overrides, e.g. "Google Places (key) is usually skipped when our records already know the company. Tick to ask it anyway."
9. **From the result.**
   - On a source line in the after-run trail whose chip says "Skipped", add a button: **"Run again with this source"**. It opens `CheckDialog` for the same companies, with that source ticked and forced.
   - "Try other sources" (`alreadyUsed`) keeps working as now.
10. **Rules that still apply when forced:**
    - the company's rules and the person's Google switch (`source_access`);
    - credits and plan limits;
    - Google values are never stored.
11. **Tests:**
    - `check_row` asks Google for a known company only when forced;
    - the finder runs despite `email_on_file` when forced;
    - the estimate goes up when research or screening is forced;
    - the API accepts `force` and ignores unticked ids;
    - frontend: the chips appear only for ticked, skippable sources and send `force` with Start.

## 5. Workstream C: advisors recording what they did (My territory)

One session. Branch `feat/advisor-activity`. This is the core of the developer note.

**Files it owns:**
- `backend/app/services/territory.py`
- `backend/app/api/territory.py`
- `backend/app/services/contact_rules.py`
- the `BusinessActivity` and `ContactPermission` models in `backend/app/models/models.py`
- `backend/app/core/migrations.py` (its own block)
- `frontend/src/plugins/leadgen/territory/*`
- `frontend/src/api/apiClient.js` (territory calls)
- `backend/tests/test_territory.py`, `test_contact_rules.py`

**Already built** (don't rebuild):
- the territory per advisor (`territory.resolve`);
- the channel pills and reasons (`contact_rules.decide`);
- log a visit, call or letter with a note (`business_activities`: `kind`, `note`, `by_id`, `by_name`, `at`);
- record or withdraw an email or call permission with wording, method and person (`contact_permissions`, never edited, new rows only);
- "Mark do not contact" on all channels (`do_not_contact`, `business_id`);
- the last touch per business (`overlays` → `last`);
- the audit of each action (`services/audit.record`);
- the per-person export switch (`operator_data_scope.allow_export`);
- the side panel (`TerritoryPanel.jsx`), which already has a `canEdit` prop, so a read-only mode exists.

### C1. Outcome on every logged contact, and lead status. Size: M

**Migration.** Extend `business_activities`. Don't create a new table: the note's "activity table" is this one. Add:
- `occurred_at` (DateTime, editable, defaults to now; `at` stays the time it was saved)
- `spoke_to` (`owner | manager | staff | no_one | ""`)
- `outcome`
- `follow_up_due` (Date, nullable)
- `follow_up_done_at` (DateTime, nullable)
- `client_id` (String, nullable, unique per org; used for offline replays in E1)
- `created_offline` (Boolean)
- `flag` (String, `""` or a reason; see C6)
- `edited_at`, `deleted_at` (DateTime, nullable)
- `salesforce_task_id` and `sync_status` (String, for F; empty until then)

Also add `kind` value `note`.

**Outcomes (D2).** Codes and the words shown:
- `no_answer`: "No answer or not in" (visit, call)
- `voicemail`: "Left voicemail" (call only)
- `interested`: "Spoke: interested"
- `not_now`: "Spoke: not now"
- `wrong_number`: "Wrong number" (call only)
- `ceased_trading`: "Ceased trading"
- `joined`: "Joined FSB"
- `do_not_contact`: "Asked not to be contacted"

A visit or a call requires an outcome. A letter doesn't: one tap logs "Letter sent", and the note is optional. A note has no outcome.

**Lead status.** Worked out from the newest activity with an outcome, per business, in this organisation. Don't store it separately; derive it in `overlays`.
- `interested` → **Interested**
- `not_now` → **Not now**
- `joined` → **Joined FSB**
- `do_not_contact` → **Do not contact**
- `ceased_trading` → **Ended**
- any other logged activity → **Contacted**
- none → **New**

**Side effects on save:**
- `do_not_contact` calls the existing `mark_dnc` straight away, so all four channels are blocked.
- `wrong_number` puts the number on do-not-contact for `call` only, with reason "Wrong number". Check that `connections.add_block` supports one channel.
- `ceased_trading` marks the business **Ended** in this organisation and keeps it out of call lists and campaigns. Reuse plan 16 step 1.4's "Ended" handling if it has landed; otherwise a per-org `DoNotContact` row with reason "Ceased trading" on every channel.

**API.** `POST /territory/business/{id}/activities` takes:
- `kind`: `visit | call | letter | note`
- `outcome`
- `spoke_to`
- `occurred_at`: not in the future, at most 30 days back
- `note`: max 1,000 characters (the existing `clean_wording` limit)
- `follow_up`: `none | 3d | 1w | 2w | YYYY-MM-DD`
- `client_id`
- `email_permission`: `{granted: true, wording, email}`, optional (see C5)

Validate outcome against kind.

**Tests:** each outcome sets the right status; `do_not_contact` blocks all channels at once; outcome required for visit and call; `voicemail` and `wrong_number` refused for a visit.

### C2. The four buttons and the outcome sheet. Size: M

**Buttons.** Every row of the list and the side panel get **Call, Visit, Letter, Note**. They must be at least 44px high and work on a phone (prototype board 7).
- **Call** shows only when `channels.call.state == "yes"` and there's a number. That includes a live Google number, but **never store that number**.
- **Visit** and **Letter** show unless the business is do-not-contact.
- **Note** always shows.

**The Call button:**
- When Call is pressed, keep `{business_id, started_at}` in `sessionStorage` and open the `tel:` link.
- When the page becomes visible again (`visibilitychange` or focus), and a call started less than 2 hours ago is waiting, open the outcome sheet with the time filled in.
- Never record call audio.

**The outcome sheet (one screen):**
- date and time (defaults to now; editable);
- who they spoke to (visit and call);
- outcome (required);
- note (optional);
- follow-up: none, 3 days, 1 week, 2 weeks, or a date;
- for a sole trader or partnership whose email is "ask": **"They said yes to email"**, which needs the email address (C5).

**Saving.**
- A Visit, Letter or Note must save in under 10 seconds on a phone.
- After saving, the row updates in place. `T.forget(org)` already clears the cached list.
- Follow prototype board 6 for the list row: status, type, area, fit, "Why now", pills, and the last line.

**Tests:** `territoryLogic.test.js` for the sheet's rules, and a component test that Call only shows when allowed.

### C3. Follow-ups. Size: S–M

- A new tile on My territory, **"Follow-ups due"**: businesses whose newest open `follow_up_due` is today or earlier. Its count goes in the tile counts, beside All / Can call now / Can email now / Visit or post first.
- A later activity on the same business by the same advisor closes the open follow-up (`follow_up_done_at`).
- Due follow-ups show first in that tile, oldest first.
- Optional: one notification a day to the advisor ("3 follow-ups due today"), through the existing notification prefs.

### C4. "Contacted recently by another advisor". Size: S

- In `overlays`, along with `last`, work out `recent_other`: the newest activity in the last **30 days** by someone other than the person viewing, as `{by_name, kind, at}`.
- The row shows it in amber ("Another advisor wrote 3 days ago"), as on board 6.
- This needs the viewer's id passed into `listing` and `detail`.

### C5. The email address a sole trader gives. Size: S

- Add `email` (String) to `contact_permissions`: the address the permission covers. It's required when `channel == "email"` and `granted`.
- In `overlays` and `facts`, when the business has a granted email permission with an address, that address is the business's email in this organisation. Mark it with the source "From the business itself" (`_label("business")` already exists), and the email channel is "yes".
- Also mirror it to a saved `LeadAccount` for the business, as `record_permission` already does for `consent_basis`.
- Exports and Salesforce may include it, because it isn't Google data.

### C6. A call logged against the rules is kept and flagged (D3). Size: S

- In `log_activity`, for `kind == "call"`, work out `contact_rules` for the business at save time.
- If the call isn't allowed (TPS, CTPS, do-not-contact, no fresh check), **save it anyway** with `flag = <the reason>`, and write `audit.record("activity.flagged", ...)`.
- Admins see flagged calls:
  - a count on Team activity (D3);
  - a filter "Calls to check" in the advisor's list.
- The advisor sees a plain note after saving: "Logged. This number is on TPS, so your administrator will see this call."

### C7. Edit or delete your own entry within 24 hours. Size: S

- Add `PATCH` and `DELETE /territory/activities/{id}`.
- Allowed only when `by_id == me` and `at > now - 24h`. Everyone else, admins included, gets 403. The note says nobody else may edit; D1 only covers creating.
- Keep the history:
  - before an edit, copy the old row to a new `business_activity_versions` table (`org_id`, `activity_id`, the old fields as JSON, `replaced_at`, `by_id`);
  - a delete sets `deleted_at` and is hidden from lists and counts;
  - neither ever removes the row.

### C8. Soft opt-in for sole traders (legal table, gap 2). Size: S

- Add a permission method `soft_opt_in` to `CR.METHODS`. The advisor or an admin records it with the basis (existing or lapsed customer, or an enquiry about a similar service) and the date.
- `contact_rules` treats it like a granted email permission.
- Every email already carries an unsubscribe link.
- Ask FSB which of their records qualify (lapsed members? enquiries?) before importing any in bulk.

### C9. Advisor CSV export. Size: S

- Add `GET /territory/activities.csv?from=&to=`: the advisor's **own** activity only, and only when `allow_export` is on.
- Columns: date, business, company number, type, outcome, who they spoke to, note, follow-up, email permission (yes/no).
- Never include Google values or licence-restricted fields.

### C10. A privacy note for advisors (D6). Size: S

- Add a short "What's recorded and who sees it" link on My territory. It explains:
  - their logged activity is seen by their regional manager and the admins;
  - no location tracking, no call recording;
  - they can see their own figures.
- Keep the wording in one constant so FSB can change it.

## 6. Workstream D: the Regional manager

One session. Branch `feat/regional-manager`.

**Files it owns:**
- `backend/app/core/permissions.py` (the role)
- `backend/app/services/team_activity.py` (new)
- `backend/app/api/team_activity.py` (new)
- `frontend/src/plugins/leadgen/team/*` (new)
- `frontend/src/plugins/leadgen/DataAccess.jsx` (the manager picker)
- its own block in `migrations.py`

**Touches `territory.resolve()` and `listing` only in D4, after workstream C is merged.**

### D1. The role and who manages whom (D4). Size: M

1. **The role.** Add **"Regional manager"** to `SYSTEM_ROLES` in `core/permissions.py`:
   - `is_admin: False`
   - description "Sees their advisors' activity and lists. View only."
   - levels: `leadgen: VIEW`, everything else `NONE`.
   Because the API is protected by path (GET needs view, every other method needs full), every POST under `/territory` already returns 403 for this role.
   - Find where system roles are created for each organisation, and make sure existing organisations, FSB included, get the new role on the next start.
2. **Who manages whom.** Add `manager_id` (String, nullable) to `operator_data_scope`. An admin sets it in Administration → Data access as "Regional manager: <name>". An advisor has at most one manager.
3. **FSB's user.** Create it through the app's own user-creation path (`POST /users` in `api/auth.py`, or the service behind it), not raw SQL:
   - organisation `org_fsb_demo`;
   - username `fsbmanager`;
   - name "FSB Regional Manager";
   - role "Regional manager";
   - `must_change_password = True`;
   - a random password, given to the owner once;
   - set `fsbuser` as one of their advisors.
   - Ask the owner for a real email address (plan 16 step 1.9 has the same gap for `fsbadmin` and `fsbuser`). This writes to the live database, so confirm with the owner just before doing it.
4. **Landing.** A person whose only role is Regional manager lands on **Team activity**. They see no Find Leads actions, Lists actions, or My territory actions.

### D2. Server-side view-only enforcement. Size: S

- The path rule above covers the territory POSTs.
- Add an explicit check in the territory write routes too: when `not terr["own"]` and the caller isn't an admin, return 403. That protects against a custom role with Leads "full".
- **Admins keep writing (D1).**
- Test: every territory write from the manager role returns 403, through the API and not only the UI.
- **Built on `feat/regional-manager` (2026-12-02):** the check is `services/team_activity.write_guard(ctx, terr)`, which raises `ViewOnly` (403). Tests: `tests/test_regional_manager_view_only.py`.
- **Still to do, after workstream C is merged** (`api/territory.py` is C's file until then): wire the check into the territory write routes.
  1. In `api/territory.py` `_business()`, which every POST route uses, after `terr = await _territory(...)`:
     `try: TA.write_guard(ctx, terr)` / `except TA.ViewOnly as err: raise HTTPException(status_code=err.status, detail=err.detail)`
     (`from app.services import team_activity as TA`).
  2. Do the same in any write route C added that doesn't go through `_business()` (for example C7's `PATCH` / `DELETE /territory/activities/{id}`, which are own-entry only anyway).
  3. Until D4 lets a manager resolve `for=<advisor>`, `territory.resolve()` already refuses `for` to anyone but an admin, so nothing is open meanwhile.
  4. Run `tests/test_regional_manager_view_only.py` and `tests/test_territory.py`.

### D3. The Team activity page. Size: M

**API.** `GET /team/activity?period=this_week|last_week|this_month|custom&from=&to=`
- A manager gets their advisors (`manager_id == me`); an admin gets everyone with districts.
- Returns team totals and one row per advisor:
  - name, districts ("territory"), last active (newest activity or sign-in);
  - businesses contacted (distinct businesses);
  - visits, calls, letters;
  - email permissions (granted `contact_permissions` by them);
  - interested, joined;
  - follow-ups overdue;
  - flagged calls (C6).
- Leave out deleted activities (C7).
- Totals must equal the sum of the rows, and must match the activity table for the period (test it).

**Badges** (only from activity they logged, as the note says):
- **"★ Champion this week":** top for businesses contacted, or for permissions captured. Ties share it.
- **"May need support":** no activity for 7 days, or more than 5 follow-ups overdue.
- **"On track":** everyone else.
- The words are constants (D6).

**Page.** Per board 6, "Sussex region · 4 advisors · this week":
- a permanent banner: "View only. You can see each advisor's activity and list, but can't log, contact or change anything for them. Every view is recorded.";
- the period picker;
- team totals;
- the table;
- clicking a row opens D4.

**Team CSV.** `GET /team/activity.csv` (counts per advisor for the period), for a manager with export rights.

### D4. The advisor's list, read only. Size: M (after workstream C is merged)

1. In `territory.resolve()`, allow `for=<advisor>` when the caller is that advisor's manager (`manager_id`), as well as admins. The result is marked read-only for a manager.
2. **Filters with counts:** All, Contacted, Visited, Called, Wrote, Email permission, Interested, Follow-ups due, Not contacted, and "Calls to check" (C6).
   - Count them over the whole territory, from `business_activities` joined to the territory's businesses (`territory_facts`). Don't count per page.
3. Each business shows type, status, fit, the Visit / Post / Call / Email pills, and the full history with notes, newest first.
   - Add search by name or postcode, and sort by last contact or by fit.
4. Reuse `TerritoryView` and `TerritoryPanel` with `canEdit={false}`. No action buttons are drawn.
5. **Audit.** Each open of an advisor's list (page 1, not every page turn) writes `audit.record("territory.viewed", target=<advisor id>, actor=<manager>)`. Test it.

## 7. Other workstreams

### B. Text and LinkedIn messages follow the email rule (legal table, gap 1). Size: S–M

One small session. Branch `fix/pecr-text-linkedin`.
- Find every place the app **sends** an SMS or a LinkedIn or social direct message to a business (the calling and SMS code, journeys, connected social).
- Make each one check the same rule as email, for that business:
  - a corporate body is allowed, with an opt-out in the message;
  - a sole trader or partnership needs consent or the soft opt-in (C8);
  - do-not-contact entries with the `social` channel apply.
- Reuse `contact_rules` and `send_readiness.pecr_corporate`. Don't write a second copy of the rule.
- If the app sends neither today, write that in this plan's Status section and close the workstream.

### E. Logging with no signal. Size: M (after C1)

1. In the browser, keep a queue in IndexedDB for activity saves that fail because there's no network.
   - Each entry carries its `client_id` (`act_<uuid>`, made on the phone) and `created_offline = true`.
   - The entry shows "Sending…" until the server confirms it.
   - Replay the queue when `online` fires, and when the app opens.
2. The server treats `client_id` as unique per organisation: a replay that already landed returns the saved row (idempotent).
3. Leave the service worker's "API is always live" rule as it is (`frontend/public/sw.js`).
4. Later (phase 2): keep the last loaded territory page in IndexedDB, so the list opens with no signal.
5. The server re-checks the rules when the entry lands. A call that turns out to be against the rules is kept and flagged (C6).

### F. Salesforce live sync. Size: L (2–3 weeks). Phase 2, blocked on FSB

**Needs from FSB:**
- a Salesforce sandbox and an integration user;
- their Lead Status picklist values;
- the consent field names (Contact Point Consent, or their own custom fields);
- how Outreach users map to Salesforce users (by email).

**Build:**
- the `salesforce_sync` connector (its "coming soon" card already exists in `connector_catalog.COMING_SOON`);
- OAuth with the integration user (JWT bearer flow);
- a settings screen per organisation for the field mapping. Don't hard-code FSB's values.

**Queue.** A `salesforce_sync_jobs` table with retry and back-off. Each activity shows "Sending…", "✓ In Salesforce" or "Failed, retrying". Target: in Salesforce within 5 minutes.

**What syncs:**
- **Lead:** created the first time an advisor logs activity on a business, not before. Fields: company, address, company number, source.
- **Task** per activity: subject "Visit – Spoke: interested", Type, Status Completed, ActivityDate = `occurred_at`, Description = who they spoke to + the note, Owner = the advisor's Salesforce user.
- **Lead Status** by the mapping (Contacted, Interested, Not now, Do not contact plus the opt-out fields). Joined is set by Salesforce.
- **Follow-up:** an open Task with the due date.
- **Email permission:** the consent fields (date, wording, method, advisor, email address).

**Read back:**
- **Joined:** schedule the existing member-file matching (`fsb_import`, `fsb_matching`) to run nightly, and mark matched businesses "Joined FSB".
- **Do not contact** set in Salesforce: a nightly query into Outreach's do-not-contact list.

**Rules:**
- Never send Google values or licence-restricted fields.
- Classify the Salesforce hosts in `core/test_copy.py` `decide()`.

**Until F lands,** advisors use the CSV export (C9) and admins use the existing "Salesforce update file".

## 8. Running this in several sessions

| Session | Workstream | Can start | Must not touch |
|---|---|---|---|
| 1 | **A** Enrich window | now | territory files |
| 2 | **C** Advisor recording (C1–C10) | now | `permissions.py`, the team files |
| 3 | **D** Regional manager: D1, D2, D3 | now (new files, plus `permissions.py`, `DataAccess.jsx`) | `territory.py` until C is merged |
| 3, later | **D4** read-only list | after C is merged into the branch D4 is cut from | — |
| 4 | **B** Text and LinkedIn | now | `contact_rules.py` (read it, call it; if it needs a change, ask session 2) |
| later | **E** offline, **F** Salesforce | E after C1; F once FSB provides the sandbox | — |

**Migrations.** Each session adds its own block to `migrations.py` with a distinct name, so merges don't conflict on the same lines.

**Merging.** The owner decides the order and when each merges into `main`. Run the full suite before each merge.

## 9. What goes in before 4 January

| Priority | Item | Size |
|---|---|---|
| 1 | A1 source names | S |
| 1 | C1 outcomes and status, C2 buttons and sheet, C3 follow-ups, C4 contacted recently, C5 sole-trader email, C6 flagged calls | about 2 weeks |
| 1 | D1 role and FSB user, D2 enforcement, D3 Team activity, D4 read-only list | about 1½ weeks |
| 2 | A2 force a source | M |
| 2 | C7 edits, C9 CSV, C10 privacy note, C8 soft opt-in | about 3 days |
| 2 | B text and LinkedIn | S–M |
| after go-live | E offline (unless FSB says advisors work with no signal) | M |
| after go-live | F Salesforce (January–February, once FSB provides the sandbox) | L |

This competes with plan 16 phase 1 (about 3½ weeks, of which step 1.7 is now inside C). Not everything fits before 4 January with one developer. The owner picks.

## 10. Questions for FSB at the next meeting

1. Is the outcome list right (C1)? Which outcomes count as a "good lead"? Suggested: Spoke: interested, and Joined FSB.
2. Which advisors does each regional manager look after (D1)? And the email address for the regional manager login.
3. Do they approve the wording of the "May need support" badge and of the privacy note for advisors (D6)?
4. Which of their records qualify for the soft opt-in: lapsed members, enquiries (C8)?
5. For Salesforce (F): a sandbox, an integration user, the Lead Status values, the consent field names, and how users map.
6. Do advisors work where there's no signal? That decides whether E comes before 4 January.

## 11. Done when (from the developer note, with the owner's changes)

**Advisor**
- [ ] Call opens the dialler. On return, the outcome sheet appears with the time filled in.
- [ ] Visit, Letter and Note each save in under 10 seconds on a phone.
- [ ] Outcome is required for a visit or a call. Email permission requires an email address.
- [ ] "Asked not to be contacted" blocks all four channels at once.
- [ ] Follow-ups appear under "Follow-ups due" on the right date.
- [ ] Another advisor sees "contacted recently" on that business for 30 days.
- [ ] A call logged to a TPS/CTPS number is kept and flagged, never refused.
- [ ] Logging with no signal works and syncs later (once E is built).

**Regional manager**
- [ ] Lands on Team activity, with no My territory actions anywhere.
- [ ] Totals and per-advisor counts match the activity table for the period.
- [ ] Clicking an advisor shows their full list, with working filters and notes.
- [ ] Any write attempt from the manager role (through the UI or the API) returns 403. Admins can still write (D1).
- [ ] Each view is in the audit log.

**Enrich window**
- [ ] Every source chip, running-source label and trail line uses the Data sources screen's name.
- [ ] A ticked source can be forced. It is then asked for every company, the trail says so, and the cost shown before Start includes it.

**Salesforce (phase 2)**
- [ ] A logged visit appears as a completed Task on the right Lead within 5 minutes, owned by the advisor.
- [ ] Lead Status and consent fields update per the mapping.
- [ ] A business that joins (member file match) shows Joined FSB in Outreach.
- [ ] Exports and Salesforce contain no Google or licence-restricted fields.
