# Pipeline automation: list to campaign, from chat or from Workflows

Status 2026-12-07: built and tested in code (backend on Postgres, frontend unit tests). Not yet checked in a browser, not deployed.

## What it does

One pipeline (a list is saved or imported, then check, then enrich, then "ready for a campaign") that can be run three ways, with the same rules each time:

1. **From the AI chat.** The assistant writes a plan. Pressing Run starts it. A check or enrich step stops and shows a price popup.
2. **From a saved Workflow.** "When a list is saved or imported" starts the run by itself. Each check or enrich stops with the same price popup.
3. **By hand in the Workflows screen.** Build the same flow from blocks, or start from the "Check, enrich, then tell me the list is ready" example.

## Rules that hold everywhere

- **Every step that costs credits shows its price first.** The popup says the list, the number of companies, the most it can cost, the balance and the room left today.
- **Approve** starts the step. The run then waits for the check to end and carries on to the next step.
- **Stop here** ends the whole plan or run at that step. Nothing is spent on it or on the steps after it, and the run says so.
- **Daily limit.** Automated steps (chat plans and Workflows) may spend at most N credits per organisation per UK day. Default 1,000. An admin changes it on the Workflows screen. A step that would go over it, or over the wallet, cannot be approved and shows why. Only what a check really cost counts toward the day.
- **A campaign is never started automatically.** The last step of the example only tells the person the list is ready.
- **Own lists only.** A chat plan can use only the person's own lists (an admin may use any). A workflow belongs to the organisation and may use any of its lists.
- **No loops.** A rule "when a check finishes, run a check" cannot be saved. Checks started by workflows that follow each other three times in a row are skipped with a line in Activity.

## Where it lives

| Piece | File |
|-------|------|
| Daily limit | `backend/app/services/automation_cap.py` |
| Paid steps in chat plans, shared price/start/settle code | `backend/app/services/agent_runs.py` (`quote_paid`, `start_paid`, `settle_paid`) |
| Approval API for plans | `backend/app/api/agent.py` (`/agent/runs/{id}/approve`, `/agent/limit`) |
| New events and actions, approval for workflow runs | `backend/app/services/workflows.py` |
| Workflow approval API | `backend/app/api/connected_home.py` (`/together/workflow-runs/{id}/approve`) |
| Events sent when a list is saved or a check ends | `backend/app/api/lead_accounts.py` (`_announce_list`), `backend/app/services/company_check_job.py` (`_announce`) |
| Popups and limit field | `frontend/src/agent/AgentWidget.jsx`, `frontend/src/workflows/WorkflowsPage.jsx` |

New Workflow events: a list received new companies, a company check finished, an enrich finished.
New Workflow actions: check the list, enrich the list, tell me the list is ready for an email campaign.

## How to test it

1. **Chat plan.** Save a list, then ask the assistant to check and enrich it. Press Run. A price popup appears. Approve: the check runs, then the enrich popup appears. Press Stop here on either: the plan ends and the summary says what was stopped.
2. **Workflow.** Workflows, Create, "Check, enrich, then tell me the list is ready". Save and switch on. Import or save companies into a list. The run appears in Activity as "Needs your approval" and a popup shows the price. Approve it, wait for the check, then approve the enrich. A notification says the list is ready.
3. **Limit.** Set the daily limit below the price. The popup shows the reason and Approve is disabled.
4. **Automated tests.** `backend/tests/test_agent_paid_steps.py` (9), `backend/tests/test_workflow_pipeline.py` (7), `frontend/src/agent/agentRuns.test.js`, `frontend/src/workflows/workflowModel.test.js`. Python tests need `TEST_DATABASE_URL` pointing at a throwaway Postgres (it is wiped).

## Not covered

- A file upload cannot be started from chat: a plan uses lists that are already saved.
- "Ready to email" is not its own step: it follows from the check.
- The daily limit and run counters are held in the database, but the in-chat plan runner and the workflow loop run inside one backend process. Not tested with several workers.
- Starting a campaign stays a manual step on the campaigns screen by design.
