# Companies House Downloader — Steps for Teammates

This tool uses **your own Companies House API key** to download only **your assigned part** of the company list.
It uses **very little CPU/RAM** (runs at low priority with 2 small threads), never touches anyone else's data, and safely remembers everything if your PC sleeps, restarts, or loses internet.

---

## Step 1 — One-time setup (2 minutes)

1. Make sure **Python 3.9+** is installed:
   - Check in Command Prompt: `python --version`
   - If missing, download from https://www.python.org/downloads/ and check **"Add Python to PATH"**.
   - **No `pip install` needed.**
2. Unzip this folder somewhere permanent (e.g. `C:\CH_Worker\`).
3. Put the two files the team lead sent you into this same folder:
   - `manifest.json`
   - **Your own** shard CSV file (e.g. `shard_2.csv` or `shard_3.csv` or `shard_4.csv`).
     > Never use someone else's shard file — each PC gets a completely different, non-overlapping list.

## Step 2 — Get your Companies House API key (if you don't have one)

1. Sign in at https://developer.company-information.service.gov.uk/
2. Create an application → create a **REST API key** (Live).
3. Copy the key. Keep it private (never send it to anyone or commit it).

## Step 3 — Start downloading

1. Double-click **`START.bat`**.
2. First time only, enter:
   - Your shard filename (e.g. `shard_2.csv`)
   - Your short name (e.g. `member1`)
3. Paste your **Companies House API key** when prompted (typing is hidden; the key is **never saved to disk**).
4. Leave the window minimized — it paces requests safely at **75% of the API limit** so your key will not get blocked, and runs at **low CPU priority** so it won't slow down your PC.

## Everyday controls

| Action | What to do |
|---|---|
| **Pause** | Double-click **`PAUSE.bat`** (or press `Ctrl+C` once in the window). Stops cleanly after the current request. |
| **Resume** | Double-click **`RESUME.bat`**. Continues from the exact next company (never re-downloads done ones). |
| **Cancel / Stop** | Double-click **`CANCEL.bat`**. Stops cleanly and **keeps all already-downloaded data**. |
| **Check progress** | Double-click **`STATUS.bat`**. Shows done / pending / failed / %. |
| **PC sleep or Wi-Fi drop** | Do nothing! It waits automatically and resumes when internet returns. |

## Optional — Auto-start when you turn on your PC

1. Save your API key as a Windows **User** environment variable named `CH_API_KEY`:
   - Press **Win** → search **"Edit environment variables for your account"** → **New...**
   - Variable name: `CH_API_KEY`
   - Variable value: *your Companies House API key*
2. Double-click **`ENABLE_AUTOSTART.bat`**.
3. To turn it off later, double-click **`DISABLE_AUTOSTART.bat`**.

## Step 4 — Send your data back

When finished (or whenever the team lead asks for a partial update):
1. Double-click **`EXPORT_FOR_SERVER.bat`**.
2. Send the generated **`shard_X_export.jsonl.gz`** file back to the team lead.
   (That file contains **only** the downloaded company JSON — never your API key.)
