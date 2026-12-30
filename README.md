# Outreach by Aivhub

Outreach is a multi-company web app for finding business leads, contacting them by AI phone call or email, booking meetings, and planning social media posts. It has three main apps that work together, plus a staff admin portal, a partner API, embeddable screens and a browser extension.

- **Backend:** Python 3.11, FastAPI, async SQLAlchemy, PostgreSQL with pgvector, Redis
- **Frontend:** React 19, Vite, served by Nginx in production
- **Live audio:** LiveKit

## What the app does

### Leads
- Search companies and people with filters for industry, area, size and more, including searches on a map.
- Company records built from public registers, bulk files and connected data suppliers, with the source of each value kept.
- Saved lists, imports from CSV or Excel, notes, deals, territories and exclusion rules.
- Email campaigns and multi-step journeys, connected mailboxes, inbound forms and website visitor tracking.
- An AI assistant that searches, explains and drafts, with its steps shown.

### Voice
- AI outbound and inbound calls, with campaigns, call lists, schedules, callbacks and live transcripts.
- Calls made by a person from the browser, with recording and transcripts.
- Meeting booking during a call, voice and assistant setup, phone numbers and WhatsApp.
- Several voice engines behind one plan, chosen per call.

### Social
- Plan, write, approve, schedule and publish posts for LinkedIn, X, Facebook, Instagram, Threads and Reddit.
- Images, carousels and video, brand look, results, reports, comments and an AI chat.

### Shared
- Organisations, roles, billing, credits, workflows, notifications and support.
- **Admin portal** (`/admin`): clients, staff, credits, supplier keys, data feeds, consent records and logs.
- **Partner tools:** public API at `/v1`, embedded screens at `/embed`, webhooks, starter kits and a browser extension.

## Run it locally

You need Docker Desktop, Python 3.11 and Node 20 or newer. Commands are for Windows PowerShell and start in the project folder.

### 1. Database and Redis

```powershell
$env:PG_SHARED_BUFFERS="512MB"
$env:PG_EFFECTIVE_CACHE_SIZE="2GB"
docker compose up -d postgres redis
```

The two settings suit a normal PC; the defaults are sized for the server. The app needs PostgreSQL and does not run on SQLite.

If you were given a copy of the team database, follow the `SETUP.md` that came with it instead.

### 2. Settings

Copy `backend/.env.example` to `backend/.env`, then set at least:

| Variable | Value |
|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://postgres:<password>@localhost:5432/aivhub` |
| `SECRET_KEY` | A long random text. It signs logins and encrypts saved keys, so keep it the same afterwards. |
| `ADMIN_PASSWORD` | The first password for the `admin` user on a new database |
| `PUBLIC_BASE_URL` | `http://localhost:8000` |
| `FRONTEND_URL` | `http://localhost:5173` |

Supplier keys (AI, phone, search, social, payments) are optional. A feature without its key stays unavailable. Many can also be added inside the app.

### 3. Backend

```powershell
cd backend
py -3.11 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Tables and migrations are applied at start-up. Check it at http://localhost:8000/health. API docs at `/docs` appear only with `EXPOSE_API_DOCS=true`.

### 4. Frontend

In a second window:

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The admin portal is at http://localhost:5173/admin. On a new database, sign in as `admin` with your `ADMIN_PASSWORD`; you choose a new password straight away. For a first admin portal account, set `STAFF_ADMIN_EMAIL` and `STAFF_ADMIN_PASSWORD`.

For browser voice calls through LiveKit, run `.\start-livekit-local.ps1`.

## Run everything in Docker

```bash
cp .env.example .env    # then set your own SECRET_KEY and passwords
docker compose up --build -d
```

| Service | Address on the host |
|---|---|
| Frontend | http://localhost:8080 |
| Backend | http://localhost:8000 |
| PostgreSQL | localhost:5432 |
| Redis | localhost:6379 |
| LiveKit | localhost:7880 to 7882 |

`docker-compose.override.yml` is picked up automatically and keeps these ports private to the machine. On a server, put a web server with HTTPS in front of the frontend. `docker-compose.new.yml` runs a second, separate copy of the app.

## Tests

```powershell
cd backend
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -m "not db"
```

Tests marked `db` need an empty PostgreSQL database with pgvector. **It is wiped on every run, so never point it at real data.**

```powershell
$env:TEST_DATABASE_URL="postgresql+asyncpg://user:pass@localhost/aiv_pytest"
.venv\Scripts\python -m pytest
```

Frontend, from the `frontend` folder:

```powershell
npm test
npm run build    # lint and production build
```

`backend/tests/known_failures.txt` lists failures that existed before the CI setup. The workflow in `.gitea/workflows/tests.yml` is started by hand.

## Project layout

```
backend/
  app/
    main.py          app start-up and routes
    config.py        settings from the environment
    api/             HTTP routes used by the app
    public_api/      the partner API (/v1)
    services/        business logic
    providers/       data supplier connections
    core/            sign-in, permissions, tenancy, migrations
    models/          database tables
    websockets/      live calls and audio
    partner_kit/     partner starter kits and browser extension
  docs/partners/     partner guides, shown as public help pages
  scripts/           data loading and maintenance scripts
  tests/
frontend/
  src/
    plugins/         leadgen, voice, scheduler (Social), calendar
    hub/             sign-in, home, navigation, settings
    adminPortal/     staff admin portal
    embed/           screens shown inside partner sites
    workflows/       workflow editor
ch_distributed_downloader/   tool for sharing a Companies House download across PCs
searxng/, livekit.yaml       settings for web search and live audio
test-data/                   sample import file
extra codes for fsb demo and data injection/   old one-off scripts, not used by the app
```

## Rules to know

- **Company data is separated** by PostgreSQL row-level security. New tables that hold a company's data must follow `backend/app/core/tenancy.py`.
- **Calling rules** are in `backend/app/services/compliance.py`. The default is Monday to Friday, 09:00 to 17:30, outside lunch; the wider option is 08:00 to 21:00. Numbers that opted out are always refused.
- **Never commit** `.env` files, database copies or lead files. `.env.local` is the one exception: it is shared and must hold test keys only.
- **Notes stay local.** `.md` files are ignored by Git, except this README and the partner guides. Demo screens go in `demo screens/`, which is also ignored.
