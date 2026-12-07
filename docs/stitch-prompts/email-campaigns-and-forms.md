# Stitch prompts: Email campaigns and Forms

Paste the **Shared brief** first in every Stitch session, then one screen prompt at a time.
Stitch works best one screen per prompt. Each screen below has a desktop (1440 wide) and a phone (390 wide) version: ask for both.

---

## Shared brief (paste first, every session)

Product: **Outreach by AIVHUB**, a sales-outreach web app for small UK B2B teams. People find companies, email them in sequences, and collect enquiries through web forms. The users are owners and sales reps, not designers or engineers. Plain words only.

Design a calm, dense-but-readable work tool. Think Linear or Stripe Dashboard, not a marketing site.

**This is a full visual redesign, not a restyle.** Keep every feature and every piece of copy. Do not copy the current layout, which is a plain list of white boxes stacked down the page. Rethink how each screen is organised:
- Give every screen one clear focal point and a stronger visual hierarchy: a large, confident page header, generous white space, and fewer boxes with borders.
- Show numbers and progress as visuals, not only text: sparkline or funnel for sent, opened, replied and booked; a timeline for campaign steps with the days between them drawn as a connected path; a live "next sends" strip.
- Replace dropdown-heavy forms with chips, segmented controls, cards you pick from, and side-by-side live previews.
- Campaign page: a horizontal or vertical timeline of steps with the person count falling off at each step, status at the top as a large pill, and the schedule shown as a week strip with the sending hours shaded.
- Forms editor: a builder with the form preview in the centre like a real page, fields as draggable blocks, and settings in a right panel instead of separate tabs where it makes sense.
- Answers: show each answer as a card or row with a clear green or red status and one-tap actions.
- Modern look: softer 14 to 16px corners, light depth with subtle shadows, one strong accent colour, a restrained second colour for status, rounded pills, smooth empty states. Light theme first; offer a dark sidebar variant.
- Treat the layout details below as a list of what must exist, not as a drawing to copy.

Layout elements that must still exist on every screen (you may restyle and reposition them):
- Left sidebar, dark navy, 236px wide, collapsible. Logo "Outreach by AIVHUB" on top. Groups: LEADS (Find Leads, Lists, My territory, Team activity), ENGAGEMENT (Email campaigns, Email Center), SETTINGS (Data sources, Email accounts, Company profile, Forms, Workflows, Administration, Plan & credits). Credits box pinned at the bottom: "500 credits" with a "Top up" link. The current page is highlighted with a soft green-tinted pill.
- Top bar, white, 56px: page title and a one-line description on the left; on the right a black "AI Assistant" button with a sparkle icon, a search box showing "Ctrl K", a bell, and a round avatar "PB" with a chevron.
- Floating round blue chat button, bottom right.
- Content area, light grey-white background, 24px padding, white cards with a 1px light border and 10px radius.

Look: font Inter. Primary action colour royal blue (#3451D1). Status pills: green for Running/Published/Sending, amber for Paused, grey for Draft/Finished, red only for destructive actions. Headings 22px bold, body 14px, labels 12px semibold grey, small print 12px grey. Tables with uppercase 11px grey column headers and thin row dividers, no zebra stripes. Buttons: primary solid blue, secondary white with border, ghost text-only. Icons: thin line icons (Lucide style). Visible keyboard focus rings. Text contrast at least 4.5:1. Tap targets at least 44px on the phone.

Phone layout: sidebar becomes a bottom tab bar (Find & email, plus a "More" sheet for the rest). Tables become stacked cards. Side drawers become full-height bottom sheets. Primary actions stay reachable at the bottom of the screen.

Writing rules: short, plain, human sentences. No jargon, no exclamation marks, no emoji. Never use the word "unverified". Never name any outside vendor or supplier. Buttons say what they do ("Start email campaign", "Save as draft"), not "Submit" or "Continue".

---

# PART A: EMAIL CAMPAIGNS

**What it is for:** A campaign is a short path of steps (emails, plus optional calls and tasks) sent to a list of people. You set it up once. It runs on its own, sends only inside working hours, and **stops for a person the moment they reply, book a meeting, opt out or say they are not interested**. Every email has an unsubscribe link and anyone on the do-not-email list is skipped. The user wants to feel safe, in control and never surprised about what goes out.

## A1. Campaigns list (the home of email campaigns)

Purpose: see everything at a glance, jump into one, start a new one.

- Page title "Campaigns", one-line description "Email sequences that stop by themselves when someone replies, books or opts out." Top right: blue "+ New campaign" button.
- Four summary cards in a row: Emails sent, Replies, Meetings booked, Waiting for your approval (shows "None" when empty, otherwise a count with a link to review).
- Tabs: All, Sending, Drafts, Finished. The active tab has a white pill background.
- Table columns: tick box, Campaign (name bold, below it "4 people" or "Nobody in it yet"), Status (pill: Sending green, Paused amber, Draft grey), Progress (thin bar with "0% done" or "No one in it yet"), Sent, Replied, Meetings, Next ("4 in progress"), and an "Open" text link. Whole row is clickable.
- Ticking rows shows a bar at the bottom with the count and bulk actions (Pause, Resume, Delete).
- Empty state: a friendly illustration-free message "No email campaigns yet" with a "+ New campaign" button.

## A2. New campaign: start screen

Purpose: get to a first draft in under a minute, three ways.

- Breadcrumb "< Campaigns". Title "New email campaign". Top right "Cancel".
- Field "Who is it for? (optional: they are added as a draft and nothing is sent)" as a dropdown, default "Add people later". Lists the user's saved lists.
- Card "Say what it is for and we write it": a large text box with the placeholder "Introduce us to dental practices in Leeds, then ring them if they have not replied". Two tick boxes under it: "Add a call", "Add a task for me". Button "Write it for me". Small note: "It uses what you wrote in About your business and never invents facts. You review everything before anything is sent."
- Card "Or start from a ready-made email campaign": a list of templates, each with a name, "3 steps", a one-line description of who it suits, and a "Use" button. Examples: "Introduce and follow up", "Email, then call", "Newly registered company", "Accounts coming due". Pagination "1-4 of 12" with previous and next arrows.
- Bottom: a secondary button "Start from a blank email" and a text link "Guided setup with a personal opening line for each person".

## A3. Guided setup, 4 steps (a stepper across the top)

Stepper: four cards in a row, each with a number or green tick, a bold name and a small grey hint. Current step has a blue outline; future steps are faded. The campaign name sits in an editable field next to the page title ("Web form leads email campaign"). Top right: "More options" and "Cancel". "Back" bottom left, one blue "Next: ..." button bottom right.

**Step 1: Audience** ("Who gets it"). Card "Who": a dropdown of lists, each showing how many can be emailed ("Web form leads (3 people can be emailed)"). Under it a green tick row: "3 people will get it". Button "Next: write the emails".

**Step 2: Emails** ("Write or generate"). Two columns.
- Left card "Emails": a strip "About your business" with a status ("AIVHUB is set up. The AI will write from it.") and links Edit and Open full page. Tabs for each email: "Email 1 · Day 0", "Email 2 · Day 3", and "+ Follow-up". Under the tabs: "Goes out first." with links "Use a template" and "Save as template". A subject field, a large body field, then "Add their:" chips (First name, Company), then "Improve with AI:" chips (Shorter, Softer ask, More formal, Clearer, Your own...), then a link "Start the emails again" with a sparkle icon.
- Right column: card "Look of the email" with a tick box "Send with my brand design" (helper text: "Add your business address. Every designed email carries it in the footer.") and a button "Set up my brand". Below it card "Preview" with a Desktop / Phone toggle, a dropdown "As seen by" (a real person from the list), and a rendered email: subject in bold, From and To lines, the body with that person's name and company filled in, and a small "Don't want these emails? Unsubscribe" footer.
- Button "Next: when to send".

**Step 3: Schedule** ("When it sends"). Card "When": a row with a green tick, "From sales@acme-demo.test" and "Ready to send." Under it: "Weekdays, 09:00 to 17:00, in your company's time, a few minutes apart." with a "Change" link. Button "Next: check and launch".

**Step 4: Check and launch** ("Last look"). Card "Before you launch" with four green-tick lines: "3 people to email", "2 emails over 3 days", "Sending from sales@acme-demo.test", "Weekdays, 09:00 to 17:00". Small print: "Every email has an unsubscribe link, and anyone on your do-not-email list is skipped." Full-width blue button "Start email campaign", under it a text button "Save as draft". If something is missing, show it as an amber line with a fix link instead of a tick, and disable the blue button.

## A4. Campaign page (the control room of one campaign)

Used for Running, Paused and Draft campaigns. The status pill changes; the main button changes (Pause / Resume / Start).

- Breadcrumb "< Campaigns". Title "Introduce and follow up" with a green "Running" pill. Under it: "4 in progress · Start a conversation with a new contact."
- Action buttons top right: Pause, Rules, Design, Ask AI, and a "..." menu.
- "..." menu items: Make a copy, Results and advice, Stop it (red), Delete (red, with bin icon).
- Row: a dropdown "Preview with a real person" (Choose someone) and a dropdown "Email" (First email, Second email...). Choosing a person fills the preview with their details.
- Bar: "4 get email".
- Card **Steps**: a vertical list. Each step shows an icon (envelope, phone, check-box, share, person), a number and title ("1. Quick idea for {{company}}"), and a grey line ("First step · Email", "After 3 days · Email"). Clicking a step opens it inline:
  - Email step: Subject field, Email body, a row of fill-in chips ({{first_name}} {{last_name}} {{company}} {{personal_line}}), an amber box "Say where you got their details" (explains the first email must say where the contact came from; two options side by side: "Automatic" with a button "Insert source line", and "Write your own" with a "Pick an example" dropdown; a badge "Not added yet" turns green when done), a dropdown "Send a form in this email: Insert form link...", a button "Test a second version", up and down arrows, and a red "Remove step".
  - "+ Add a step" opens a menu with a title and one-line hint each: Email (sent for you inside the sending hours), Call (your AI caller rings them), Email to write yourself (becomes a task with the text ready), Call task (a task for you to ring them), Task (anything else you do by hand), Social task (like, comment or message on social), LinkedIn task (a reminder: LinkedIn is never automated), Letter task (a reminder to post a letter).
- Card **When emails go out**: a label/value list: Sending days and hours; Sending now?; Speed ("One email about every 2 minutes, at most 40 a day..."); First emails done by; Follow-ups ("Step 2: 3 days after step 1..."). Small print: "This is an estimate."
- Card **People (4)** with an "+ Add people" button. Collapsed by default; opens to show: a dropdown "From one of your lists", a paste box "Or paste people (email, first name, last name, company; one per line)", then a list of people. Each person row: email in bold, company and address in grey, a status line ("In progress · step 1 of 3 · next goes in the next sending window"), and an "x" to remove.

## A5. Rules drawer (slides in from the right, 480px; bottom sheet on phone)

Title "Rules" with the campaign name below. Contents, top to bottom:
- A grey summary box in one sentence ("Emails go out Mon, Tue, Wed, Thu, Fri, between 09:00 and 17:00, from sales@acme-demo.test.").
- "Send emails as": selectable chips, one per connected mailbox. Helper: "Pick one or more. The campaign spreads its emails across them."
- "Send on": seven day chips Mon to Sun (weekdays selected).
- Three fields in a row: From (time), Until (time), Most emails a day (number; "0 means no extra limit.").
- "Stop for a person when they": chips Reply, Book a meeting, Opt out, Say they are not interested, Send back a form. Helper: "Replying, booking a meeting and opting out always stop it, so nobody who answers is written to again." (the first three are locked on).
- "Before each email goes": a chip "Let me read and approve it". Helper: "Always on while a mailbox is still warming up."
- A "More options" button (reveals advanced settings) and a black "Save" button.

## A6. Design drawer

Title "Look of the emails". Card with the tick box "Send with my brand design" and a "Set up my brand" button. Note: "This is how they would look. The design is off, so emails go out as plain messages." Preview with a Computer / Phone toggle: subject line, then the email on a white card with a coloured top edge, the body, a divider, and footer links "Unsubscribe | Why you got this". Orange hint "Add a logo or a brand name so the email has a header." Small print: "Only emails are designed. Calls and tasks are not changed. Buttons: write a line like [Book a call](https://your-link) on its own."

## A7. Results and advice drawer

Title "Results and advice". A grid of six numbers: People, Sent, Opened, Replied (with %), Bounced (with %), Waiting on you. Table "Each step": one row per step with columns Step, Sent, Delivered, Opened, Replied, Booked, Bounced, Opted out (each rate in brackets). Block "Advice from the numbers" with a sparkle icon and one or two plain sentences ("Nothing stands out yet. Give it more sends before changing anything."). Show an example with real numbers and a short, specific piece of advice.

## A8. States to show

Draft campaign (blue "Start" button, "Nobody in it yet" prompt to add people), Paused campaign (amber pill, "Resume" button), a campaign with replies (a "Replied" pill on the person row, a link to open the conversation), and an approval-needed banner at the top of the list page.

---

# PART B: FORMS

**What it is for:** Build a web form, share its link or paste it into a website, and **every answer with a working email address becomes a lead** in the list the user chooses. Each answer is checked first (does the email's domain accept mail?). Good answers are saved as leads, bad ones are blocked and can be saved by hand. The user wants it to feel like a simple form builder that quietly feeds their sales list.

## B1. Forms overview

- Top bar title "Forms" with description "Build a web form, share its link, and every answer with a working email becomes a lead in the list you choose."
- Row: tabs "All 3", "Published 2", "Draft 1"; a search box "Search forms"; a grey total "5 answers"; blue button "+ New form" on the right.
- Table, sortable by clicking headers (Form, Status, Answers, Waiting, Last changed with an arrow): tick box, Form (bold name, "2 fields" below), Status pill (Published green with dot, Draft grey), Answers (number), Waiting (number or a dash: answers still being checked), Last changed ("Today"), then actions: "Copy link" (only when published), "Open", and a bin icon.
- Ticking rows shows a floating bar: "2 forms ticked · 2 published · 5 answers" with buttons Copy links, Unpublish, and a red Delete, plus a close "x".
- Empty state: "No forms yet" with a "+ New form" button.
- Create dialog: a small modal "Name your form" with one text field and "Create form" / "Cancel".

## B2. Form editor: shared frame

- Top: link "< All forms", an editable name field ("Customer feedback"), and a status word (Draft / Published). Right side: bin icon "Delete", a grey "Save" (turns active when there are changes), and a blue "Publish". On a published form the blue button reads "Publish changes" and a text button "Unpublish" appears.
- Tabs under it: Fields, Settings, Share, Answers (with the count, "Answers (5)").

## B3. Fields tab

Two columns. Left card: a list of fields. Each row shows the label, the type in grey ("Name · required"), up and down arrows, and an "x" (the email field cannot be removed; the up/down arrows disable at the ends). Clicking a row opens it: Label, placeholder, a "Required" tick, a "Save this answer as" dropdown (Contact name, Email, Phone, Company name, Website, Job title, Industry, Region, Notes, or "Keep as the form's own question"), and for dropdowns a place to type the choices. At the bottom: "Add a field" with a dropdown "Choose a type..." (Name, Email, Phone, Text, Dropdown, Checkbox). Maximum 20 fields; show the message "A form can hold up to 20 fields."
Right card: live **Preview** of the form exactly as visitors see it: title, each field with its label and a red star when required, and a "Submit" button.

## B4. Settings tab

One card, one column of labelled fields, each with a short grey helper line:
- "Add new leads to this list": dropdown ("A list named 'Web form leads'" or an existing list) plus a name field for a new list.
- "Message after sending" (default "Thanks, we got your details.").
- Tick box "Ask for a work email (refuse Gmail, Outlook and other free mailboxes)".
- "Only accept these email domains" (placeholder "acme.co.uk, acme.com"; "Leave empty to accept any.").
- "Websites that can embed the form in a frame" (helper: "This only controls where the form can be shown in a frame. It does not stop anyone from sending answers to your link. Your own hosted link always works.").
- "Privacy line under the form" (placeholder "By sending this form you agree we may contact you about your enquiry."; "Shown under the Submit button. The wording and time are saved with each answer.").
- "Most answers accepted in 24 hours" (number, 200; "Stops a flood of fake answers from filling your leads.").
- Footer note: "Save, then Publish changes to put edits on the live form."

## B5. Share tab

Shown before publishing: an empty state "Publish this form to get its link" with a blue "Publish" button.
After publishing, one card:
- "Link to the form page": read-only field with a "Copy" button.
- "iframe for your website": a code box with the embed snippet and a "Copy" button.
- Warning text: "The link is public: anyone who has it can send an answer. If it gets misused, make a new one and the old link stops working at once."
- A secondary button "Make a new link" (asks for confirmation).

## B6. Answers tab

Empty state: "No answers yet. Share the link to start getting them."
With answers, a table: Received ("Today"), Email, Answers (the person's replies, such as "Name: Sara Khan"), Status, and an action. Status values: "Checking" (grey), "Saved as a lead" (green) with an "Open lead" link, "Blocked · The email's domain cannot receive mail." (red text) with a "Save as lead" button so the user can override it. On the phone, each answer becomes a card.

## B7. The public form page (what a visitor sees)

A clean, standalone page with no app chrome: the form title, the fields, a "Submit" button, the privacy line underneath, and a "Thanks, we got your details." confirmation state. It must also work inside a small iframe (520px high). Include an error state for a bad email and one for "work email only".

---

## Notes for the designer

- Keep every feature listed. Do not invent new ones.
- Keep copy as written; it was chosen to be plain and honest.
- Show real-looking data, not "Lorem ipsum": UK dental practices, names like Priya Shah, domains ending .co.uk.
- Deliver every screen at 1440 and at 390 wide.
