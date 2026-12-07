# ☕ Brewed

**Keep your network warm.**

Brewed is a personal assistant that runs every morning by about 6:30am Eastern on GitHub Actions.
It reads LinkedIn message notifications, school email and recruiting emails from Gmail, uses Claude to
work out what needs a reply, what to attend, and what to do (and by when), remembers
it all in Supabase, and emails a short briefing to your own inbox.

## How it works

```
Gmail search queries ──> gmail_source.py ──> skip already-seen (db.py)
                                                    │
                                                    v
          briefing email <── briefing.py <── Supabase <── triage.py (Claude Haiku)
          phone push     <── notify.py   <──┘
```

| File | What it does |
|---|---|
| `config.py` | Sources (Gmail queries), model, target companies and fields, timezone |
| `gmail_source.py` | Gmail login, fetching and parsing emails, sending the briefing to yourself |
| `triage.py` | Claude prompt, JSON validation, one retry on malformed output |
| `db.py` | Supabase reads and writes, de-duplication, task merging |
| `people.py` | Tracks who you talk to, the going-cold rule, Claude-written check-in lines |
| `network.py` | Companies (with industries), interactions, and the network backfill |
| `warmth.py` | The 0-100 warmth score and its color bands |
| `applications.py` | Job applications: matching emails to applications, status rules, ghosting |
| `brain.py` | What goes in the Brain graph (nodes, links, time travel, who to reach out to) |
| `linkedin.py` | Imports your LinkedIn Connections.csv (match, merge, no duplicates) |
| `notify.py` | Phone pushes with ntfy: the morning summary and failure alerts |
| `topics.py` | Claude tags each person with 1-3 topics so people with shared interests link up |
| `briefing.py` | Builds the phone-friendly briefing (plain text, plus an HTML version for the email) |
| `demo.py` | Demo mode: a made-up network kept in memory (never in your database) |
| `design.py` | The design system: every color, font and size (the app, the Brain graph and the email read it) |
| `commands.py` | Terminal commands for tasks and people |
| `main.py` | Runs everything; `--dry-run`, `--days`, and the commands below |
| `auth_setup.py` | One-time local Google login that prints your refresh token |
| `schema.sql` | Database tables (safe to re-run after updates) |
| `.github/workflows/briefing.yml` | The daily schedule |
| `.streamlit/config.toml` | Streamlit's theme (repeats design.py's main colors) |
| `webapp/theme.py`, `webapp/styles.css` | The custom CSS every page loads (cards, buttons, phone tweaks) |
| `student_profile.py` | Your internship-search profile, and reading your resume with Claude |
| `webapp/profile_form.py` | The profile form (on the Finder page: first-visit set-up and Edit profile) |
| `listings.py` | Internship listings: company job boards, community lists on GitHub, optional Adzuna; merging and closing |
| `matching.py` | Which listings fit your profile: a free filter, then Claude's 0-100 scores (saved, rescored only when needed) |
| `outreach.py` | People you know at each listing's company, their ranking boost, and the "Reach out first" message |
| `app_pages/finder.py` | The Finder page: ranked internship matches, filters, Save / Dismiss |
| `webapp/layout.py` | The dashboard layout: stat tiles, a main column and a side panel |
| `webapp/access.py` | Who can log in: the owner (real data) and viewers (always the demo) |
| `webapp/feedback.py`, `app_pages/feedback.py` | The 💬 Feedback button and form, and the owner-only list |
| `webapp/errors.py`, `app_pages/errors.py` | The friendly "Something went wrong" card, and the owner-only Error log |
| `webapp/welcome.py`, `webapp/empty.py` | The first-login welcome screen, and what each page shows before it has data |

## Setup (in this order)

### 0. Local environment

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

`.env`, `credentials.json` and `token.json` are in `.gitignore`. Never commit them.

### 1. Anthropic API key, with a spending limit

1. Go to [console.anthropic.com](https://console.anthropic.com), then **API Keys**, then **Create key**.
2. Under **Billing**, set a monthly spending limit (for example $5). Triage uses
   Claude Haiku, so a normal day costs around a cent.
3. Put the key in `.env` as `ANTHROPIC_API_KEY`.

### 2. Supabase project

1. Create a free project at [supabase.com](https://supabase.com).
2. Open **SQL Editor**, paste all of `schema.sql`, and click **Run**. Run it again
   whenever `schema.sql` changes; it only adds what's missing.
3. Open **Project Settings**, then **API Keys**. Copy the project URL and the **secret** key
   (`sb_secret_...`, or the legacy `service_role` key) into `.env` as `SUPABASE_URL`
   and `SUPABASE_KEY`. Never use the publishable/anon key: Row Level Security
   blocks it on purpose.

### 3. Google: switch the app to "In production", then get a refresh token

While a Google OAuth app is in **Testing**, refresh tokens expire after 7 days and
the daily run would start failing. So, before automating:

1. Google Cloud Console: **APIs & Services**, then **OAuth consent screen** (or
   **Google Auth Platform**, then **Audience**), then **Publish app**, so it shows "In production".
   You don't need Google's verification for personal use. You'll just see an
   "unverified app" warning when you log in.
2. Run the login on your computer:
   ```bash
   python auth_setup.py
   ```
   Approve access in the browser, and paste the three printed `GOOGLE_*` lines into `.env`.
3. Set `MY_EMAIL` in `.env` to that same Gmail address. The app refuses to send
   unless `MY_EMAIL` matches the logged-in account, and it never emails anyone else.

Test locally:

```bash
python main.py --dry-run
```

### 4. GitHub secrets

In the GitHub repo: **Settings**, then **Secrets and variables**, then **Actions**, then
**New repository secret**. Add each of these with the same value as in your `.env`:

| Secret | From |
|---|---|
| `GOOGLE_CLIENT_ID` | `auth_setup.py` output |
| `GOOGLE_CLIENT_SECRET` | `auth_setup.py` output |
| `GOOGLE_REFRESH_TOKEN` | `auth_setup.py` output |
| `ANTHROPIC_API_KEY` | Anthropic Console |
| `SUPABASE_URL` | Supabase API settings |
| `SUPABASE_KEY` | Supabase API settings (secret key) |
| `MY_EMAIL` | your Gmail address |
| `NTFY_TOPIC` | your private ntfy topic name (see "Phone pushes" below) |
| `APP_URL` | your Streamlit app's address (after deploying; tapping a push opens it) |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | optional: a free Adzuna developer key, only if you turn on `USE_ADZUNA` |

Secrets are encrypted and never shown in logs. If you re-run `auth_setup.py`,
update `GOOGLE_REFRESH_TOKEN` here too.

### 5. Test with workflow_dispatch

1. Push the code so `.github/workflows/briefing.yml` is on `main`.
2. Go to **Actions**, then **Morning briefing**, then **Run workflow**. "Dry run" is ticked by
   default: the briefing is printed in the run's log instead of emailed.
3. When the log looks right, run it again with "Dry run" unticked. The briefing
   should land in your inbox.
4. From then on it runs by itself every morning at about 6:17am Eastern. GitHub can
   start scheduled runs late or skip them on busy days, so set up the
   [backup trigger](#7-backup-trigger-cron-joborg) too.

**When it runs.** Two crons in UTC, because Eastern time moves for daylight saving:
10:17 UTC (6:17am EDT in summer, 5:17am EST in winter) and 11:17 UTC (7:17am EDT,
6:17am EST). Scheduled runs before 6am Eastern skip themselves, so the 6:17am one sends.
Minute 17 instead of :00 or :30 because those are GitHub's busiest (most delayed)
minutes. A run GitHub delays until later still sends if nothing went out yet today.

**Never two briefings a day.** Every real run first claims the day in the
`briefing_sends` table (**re-run `schema.sql`** once to create it). Any later run that
day, from the second cron, the backup, a late GitHub run or a click, sees the claim
and stops in seconds, before reading Gmail or calling Claude. If a run fails before
sending, it gives the claim back so the next trigger can retry; if it fails after
sending (say, the phone push), it never re-sends. Two runs at once can't both send:
the workflow runs one at a time, and the database only accepts one claim per day. Dry
runs don't claim anything. Without the table the run still sends, and the log warns
you.

If a run fails, your phone gets a high-priority push naming the step that broke
("⚠ Brewed: morning run failed at Gmail login") with a one-line reason; tap it to open the
run's log. The run also shows red in the **Actions** tab, and GitHub emails you.

### 6. Phone pushes (ntfy)

Every morning you get one push with names and counts only, never email text:

> **☕ Brewed · Mon 12/7**
> 3 due today (1 overdue) · Adamian tour today 3:30pm · Fidelity · Data Analyst Intern → Interview · 2 to reconnect

It's only sent when something is due or overdue, an event is today, an application
changed, or someone is going cold. If an overdue task is high priority, the push is
high priority too. Tapping it opens the app.

1. In the ntfy iPhone app, subscribe to a topic with a long, random name (anyone who
   knows the name can read it). For example, run
   `python -c "import secrets; print('brain-' + secrets.token_urlsafe(16))"`.
   Topic names can only use letters, numbers, `-` and `_`.
2. Put it in `.env` as `NTFY_TOPIC=...`, and as the `NTFY_TOPIC` GitHub secret.
3. Test it: `python main.py --test-push`.
4. After deploying the app ([Deploying the web app](#deploying-the-web-app)), add its
   address as `APP_URL` in `.env` and as a GitHub secret.

Dry runs print the push in the log instead of sending it.

### 7. Backup trigger (cron-job.org)

GitHub's scheduler can skip a morning. A free outside scheduler starts the workflow
too, at 6:25am Eastern, through GitHub's API. Whichever run comes first sends; the
other stops (see "Never two briefings a day" above).

1. **Make a token that can only start this repo's workflows.** GitHub, your picture,
   **Settings**, **Developer settings**, **Personal access tokens**, **Fine-grained tokens**,
   **Generate new token**.
   - Name: `brewed-backup-trigger`. Expiration: 1 year at most (put a reminder in
     your calendar to make a new one).
   - Repository access: **Only select repositories**, then this repo only.
   - Permissions, Repository permissions: **Actions: Read and write**. Leave everything
     else at "No access" (Metadata: Read-only is added automatically).
   - Generate, and copy the token. It can run, cancel and delete runs of this repo's
     workflows, and read their logs; it can't read or change your code or secrets.
2. **Create the job.** Sign up at cron-job.org, then **Create cronjob**.
   - Title: `Brewed backup`.
   - URL: `https://api.github.com/repos/<your-username>/<this-repo>/actions/workflows/briefing.yml/dispatches`
   - Schedule: every day at **6:25**, and set the job's **time zone** to
     `America/New_York` (it then follows daylight saving by itself).
   - Advanced: request method **POST**, and these headers:
     - `Accept: application/vnd.github+json`
     - `Authorization: Bearer <the token>`
     - `X-GitHub-Api-Version: 2022-11-28`
     - `Content-Type: application/json`
   - Request body: `{"ref": "main", "inputs": {"dry_run": "true"}}` for now.
3. **Test it.** Use cron-job.org's **Test run**. GitHub answers **204** (success, no
   content), and a new "workflow_dispatch" run appears in **Actions**. With `"true"`
   it's a dry run, so nothing is emailed. A 401 means a wrong token; 403 means it lacks
   Actions write; 404 means the URL (user, repo or file name) or the repo access.
4. **Switch it on.** Change the body to `{"ref": "main", "inputs": {"dry_run": "false"}}`
   and save. Also turn on cron-job.org's failure notifications for the job.

If the token expires or leaks: delete it in GitHub (same page) and make a new one; the
crons keep working without it.

### Privacy cleanup

Every morning run erases the full text of emails older than 30 days from Supabase
(`RAW_TEXT_KEEP_DAYS` in `config.py`). Summaries, tasks, people and applications are
kept; Claude only needs the full text on the day an email arrives. The app never shows
email text at all.

## The web app (running locally)

A private Streamlit app (`app.py` + `app_pages/`) is your home base: Today's tasks with
✅ Done / ⏰ Snooze / ↗ Open buttons, the latest briefing, and who to reconnect with;
a **Calendar** of due dates, events and application deadlines; **Applications**, a board
of every job application by status (add one, change status, add notes); **Finder**,
internships ranked for you (see below); **People**, with a
page per person (notes, timeline, open tasks, check-in line, and buttons to set
importance, add a note or log contact); and **Log a chat**, a quick form for coffee
chats, calls and events that creates a thank-you task (with a message Claude writes
from your notes), a 4-week follow-up, and a task for anything you promised; and
**Brain**, your whole network as a 3D graph you can spin around, Obsidian-style
(people colored by warmth, plus companies, schools, topics, applications, events and
notes), with a 2D view, search, filters, a time-travel slider, and a **Who should I reach
out to?** button. Only your Google account sees your data; anyone else who logs in gets the demo.

**LinkedIn connections.** On the People page, **Import LinkedIn** takes the
`Connections.csv` from LinkedIn's data export (the dialog has the steps). It matches
people by LinkedIn URL, then email, then name + company, so re-importing a newer export
never creates duplicates; for people you already have it only fills in blanks. New
people start at importance 1 with "LinkedIn connection, <date>" as how you met.

**Topics.** Claude tags each person with 1-3 broad topics ("Data analytics", "Sports")
from their role, company, your notes and the one-line summaries of their messages (never
names, email addresses or email text). People are re-tagged only when that changes, so
most mornings cost nothing. The morning run tags up to 400 people; after a big import,
run `python main.py --topics` once to tag everyone right away.

The Brain graph uses [3d-force-graph](https://github.com/vasturiano/3d-force-graph)
(built on three.js), which your browser loads from the jsDelivr CDN. Only names and
short labels are sent to the graph, never email text.

1. **Create a Google login client for the app.** This is a different client from
   `credentials.json`.
   1. In Google Cloud Console, go to **APIs & Services**, then **Credentials**, then
      **Create credentials**, then **OAuth client ID**.
   2. Application type: **Web application**.
   3. Authorized redirect URIs: `http://localhost:8501/oauth2callback`. You'll add
      the Streamlit Cloud address here when you deploy.
   4. Copy the client ID and secret.
2. **Make your local secrets file:**
   ```bash
   cp .streamlit/secrets.toml.example .streamlit/secrets.toml
   python -c "import secrets; print(secrets.token_hex(32))"
   ```
   Fill in `OWNER_EMAIL`, `OPEN_DEMO`, `SUPABASE_URL`, `SUPABASE_KEY`,
   `ANTHROPIC_API_KEY` (the same values as in `.env`; the app never reads `.env`), and the
   `[auth]` section. Use the printed random string as `cookie_secret`. `secrets.toml` is
   gitignored.
3. **Run it:**
   ```bash
   streamlit run app.py
   ```
   It opens http://localhost:8501. Log in with Google: your account gets your data, any
   other gets the demo (or "Access denied" in invite-only mode, below).

**Who can log in.** `OWNER_EMAIL` is you: your real data and every page. Everyone else
is a viewer: always in demo mode (made-up data), and they can't turn it off, import
LinkedIn connections, upload a resume, or open Settings or the owner-only pages. Who
counts as a viewer is up to `OPEN_DEMO` in the secrets:

- `OPEN_DEMO = true`: anyone who signs in with Google (with a verified email).
- `OPEN_DEMO = false`, or left out: invite-only. Just the addresses in `VIEWER_EMAILS`
  (comma-separated, optional); any other account sees "Access denied." Leaving it out
  means invite-only, so a missing setting never opens the app up.

Change it in the secrets (on Streamlit Cloud: the app's **Settings**, **Secrets**); no code
change. Viewers never touch your data and the demo never calls Claude. Their email is
saved only to remember they've seen the welcome screen (`user_state`) and with any
feedback they send or error they hit.

**Feedback.** Every page has a **💬 Feedback** button in the bottom-right corner. It
opens a short form (what's good, what's confusing, anything else) and saves it to the
`feedback` table with the page and the sender's login email, even from demo mode, so
**re-run `schema.sql`** once to create the table. Only you can read it: **Feedback** in the
sidebar lists everything newest first, with filters by page (hidden while demo mode is
on, since it's real data).

**When something breaks.** Nobody sees a traceback. If a page hits an error, a short
"Something went wrong" card with a refresh hint shows instead, and the real error (page,
type and message, the traceback, who hit it, and whether it was demo mode) is saved to
the `errors` table (the same `schema.sql` re-run creates it) and printed to the terminal.
The same error is saved once per visit, not on every rerun. Only you can read them:
**Error log** in the sidebar, newest first, filterable by page (hidden in demo mode). On
the card, you also get the error message under **Details**. Errors outside a page (say, a
button's action) get Streamlit's own short message instead (`showErrorDetails = "none"`
in `.streamlit/config.toml`); those are only in the terminal / Streamlit Cloud logs.

**Demo mode.** To show the app without your real data, turn on **Demo mode** in the
sidebar, or open the app with `?demo=1` at the end of the address. Every page then shows
a made-up network: about 150 people at 30 invented companies, six months of chats with a
mix of warm and cold contacts, 8 applications, upcoming events, tasks and a briefing. A
violet **DEMO** badge sits at the top of every page. Buttons work, but they change an
in-memory copy that belongs to that browser tab only, never Supabase, and demo mode never
calls Claude. Reloading keeps you in the demo with fresh data; **Reset demo data** does
the same without reloading. Turn the toggle off to see your own data again.

**Today** is a dashboard: four tiles (due today, overdue, chats this week compared
with the same days last week, active applications), your tasks by urgency and the
morning briefing, and a side panel with the top 3 people to **reach out to** (with
check-in lines to copy), the **next 7 days** at a glance, and your **weekly networking
goal** ("2 of 3 chats this week": coffee chats, calls and events since Monday). The goal
starts at `WEEKLY_CHAT_GOAL` in `config.py`; change it in **Settings**. **Re-run
`schema.sql`** to add the column it's saved in (until then it stays at the default).
On a laptop the side panel sits on the right; on a phone it comes after the tasks.

**Calendar** has tiles for today, the next 7 days (and the busiest day), events in the
next 30 days and anything overdue, with the month or week view on the left and, on the
right, an **agenda** for the next 7 days and an **overdue** list. Tap any item for its
details.

**Applications** has tiles for active applications, interviews, offers and your
response rate (how many heard back: an assessment, interview, offer or rejection), with
the board on the left and, on the right, a **pipeline** chart (how many reached each
stage), applications **waiting 14+ days** with no news (each with a follow-up message to
copy), and **upcoming deadlines** (next steps and saved-listing deadlines in the next 3
weeks).

**Finder** has tiles for matches (and how many are new this week), strong fits (score
80+), matches where you know someone, and deadlines in the next 7 days, with the matches
on the left and, on the right, how **complete your profile** is (and the most useful
thing to add next), your **target companies** with open matches and who you know at
each, and a **watchlist** of the listings you saved, soonest deadline first.

**People** has tiles for everyone you know (and how many you added this month), warm
connections, people going cold (★★ or ★★★ and 30+ days quiet) and key contacts (★★★),
with the list on the left and, on the right, a **warmth** bar (hot to frozen), who's
**cooling this week** (drops a warmth level in the next 7 days unless you reach out),
your **top companies** by people you know (tap one to filter the list), and who you
**recently added**.

**Log a chat** has tiles for chats this week (against your goal), the last 30 days, your
goal streak (full weeks in a row that met the goal) and open follow-ups from chats, with
the form on the left and, on the right, a mini profile of the person you pick (warmth,
last contact, notes and open tasks), your **recent chats**, and a few **good coffee chat
questions**.

A **person's page** has tiles for their warmth (and how it changed in the last 30 days),
last contact, touchpoints in the last 90 days and open tasks, with notes and the
timeline on the left and, on the right, a **warmth over time** chart, a card for their
**company** (who else you know there and your applications there), and **their tasks**.
The Brain page's side panel shows the same details in one narrow column.

**First visit.** The first time an account logs in, a welcome screen features the
**Internship Finder**, explains the app in three points, and offers ways to start: **Try
the internship finder** (the main one), **Log a chat**, **Import LinkedIn**, or **Try demo
mode** (or **Skip for now**, which goes to the Finder's profile set-up if you have no
profile yet). It shows once per account, remembered in the
`user_state` table (just the login email and when), so **re-run `schema.sql`** after this
update. Without that table it still works but comes back on each new visit. Reopen it
any time with **About Brewed** in the sidebar. Every page also has a helpful empty state:
before there's anything to show, it says what the page is for and gives one button to
get started (for example, People offers **Import LinkedIn**).

The app caches data for 1 minute (🔄 refreshes). Done and Snooze save to Supabase
immediately and behave exactly like `--done` in the terminal.

## Deploying the web app

The app runs on [Streamlit Community Cloud](https://share.streamlit.io) (free) straight
from your private GitHub repo. Everything it needs is in `requirements.txt` and its
Secrets; it never reads `.env`, `credentials.json` or `token.json`, and dates use
`TIMEZONE` from `config.py` (Cloud servers run on UTC).

1. **Push to GitHub.** Commit and push `main`. Secrets stay out of git
   (`.gitignore` covers `.env`, `credentials.json`, `token.json` and
   `.streamlit/secrets.toml`).
2. **Connect GitHub.** Sign in at share.streamlit.io with GitHub. For a private repo,
   also click your username (top left), then **Settings**, **Linked accounts**, and under
   Source control **Connect here**, then **Authorize streamlit**.
3. **Create the app.** **Create app**, then **Yup, I have an app**. Repository: this repo;
   branch: `main`; main file path: `app.py`. Under **App URL**, pick a subdomain you'll
   keep (e.g. `brewed-yourname`), because Google login needs the exact address.
4. **Advanced settings.** Python version: 3.14 if it's listed (what this was built
   with), otherwise 3.13. Secrets: paste your local `.streamlit/secrets.toml` with
   **one change**: `redirect_uri = "https://<subdomain>.streamlit.app/oauth2callback"`.
   Check `OPEN_DEMO` (`true` lets anyone with a Google account try the demo). Keep
   `ANTHROPIC_API_KEY` and the other top-level keys above `[auth]`. Then **Save** and **Deploy**.
5. **Add the address to Google.** Google Cloud Console, **APIs & Services**,
   **Credentials**, your **Web application** client (not the Desktop one), **Authorized
   redirect URIs**: add `https://<subdomain>.streamlit.app/oauth2callback` (keep the
   localhost one for running locally). Save; it can take a few minutes to apply.
6. **Let people in.** Apps from a private repo start private on Streamlit, so visitors
   would need a Streamlit invite first. Easier: **Share**, then **Make this app public**.
   Your repo stays private, and Brewed's own Google login still decides who gets what:
   your data only for `OWNER_EMAIL`, the demo for everyone else (or only `VIEWER_EMAILS`
   with `OPEN_DEMO = false`).
7. **Tell the morning push.** Add `APP_URL` = `https://<subdomain>.streamlit.app` as a
   GitHub Actions secret (repo **Settings**, **Secrets and variables**, **Actions**) and in
   `.env`. Tapping the phone push then opens the app.

To change testers or keys later: your app's **Settings**, then **Secrets**, edit, Save
(the app restarts). Pushing to `main` redeploys automatically. Apps with no visits for
12 hours go to sleep; the first visit after that wakes it up (about a minute). Errors
from Cloud show up in the Error log page and under **Manage app** (bottom right) as logs.

## Everyday commands

```bash
python main.py --list             # open tasks with IDs
python main.py --done "Debayan"   # mark matching tasks done (asks first)
python main.py --done 12          # mark task #12 done
python main.py --dry-run          # preview today's briefing without emailing
python main.py --days 7 --dry-run # backfill the last week

python main.py --people                   # everyone tracked: importance, last contact
python main.py --importance "Debayan" 3   # 1 = default, 2 = keep warm, 3 = key contact
python main.py --contacted "Debayan"      # log a coffee chat or call as today's contact
python main.py --backfill-people          # build people from already-saved messages
python main.py --backfill-network         # people + companies + interactions (safe to re-run)
python main.py --backfill-applications --days 120   # one-time: find past applications (asks first)
python main.py --topics                   # tag people with topics now, e.g. after a LinkedIn import (asks first)
python main.py --test-push                # send a test notification to your phone
python main.py --refresh-listings         # read every internship source now (the morning run does this daily)
python main.py --match                    # score your best-matching listings with Claude (shows the cost, asks first)
```

### Job applications

The `applications` source in `config.py` catches recruiting emails (Workday, Greenhouse,
Lever, Ashby, iCIMS, SmartRecruiters, Handshake, and subjects like "your application",
"interview", "assessment", "next steps", "offer"). LinkedIn and School emails are
checked too. Claude pulls out the company, role, status and next step, and the
morning run keeps one row per company + role:

- Status only moves forward (Applied → Assessment → Interview → Offer); Rejected and
  Withdrawn can happen any time. You can set any status by hand in the app.
- Assessments and interviews become tasks, linked to the application.
- No news for 30 days → Ghosted (a new email brings it back).
- Changes show up in the briefing ("Fidelity · Data Analyst Intern → Interview").
- **Interested** is for listings you saved in the Finder but haven't applied to. They
  sit in their own section above the board (with the listing's deadline), aren't
  counted in your stats and never go ghosted. Move one to Applied when you apply and
  the applied date is set to that day.

To fill the board with past applications, run the backfill once. It prints how many
emails it found and the estimated Claude cost, and only runs if you type `y`.
Re-running skips emails it already checked.

### Internship finder: your profile

The finder starts from a short profile: name, school, major(s), graduation year, the
roles, industries and locations you want (or remote), and target companies (prefilled
from `TARGET_COMPANIES` in `config.py`). It lives on the **Finder** page: with no
profile yet, the Finder opens on the form (the welcome screen's **Try the internship
finder** and **Skip for now** both lead there, and you can skip it again). Once it's
saved, the Finder shows a compact summary with **Edit profile**. Settings links there
too, so there's one form. **Re-run `schema.sql`** to add the `profiles` table.

**Resume (optional).** Upload a PDF and tap **Fill in from resume**: Claude
(`RESUME_MODEL`, one small request) pulls out your skills and experience, plus your
name, school, majors and grad year where those are still empty. Everything lands in the
form for you to check and edit (experience is an editable table) before you press
**Save**. Claude is told to copy only what the resume says, never to invent anything.
The PDF is sent once and never stored; only what you save is kept. In demo mode the
file isn't read or sent anywhere: a sample result fills in so you can try the review
step.

### Internship finder: where listings come from

Every morning, before the briefing, the run collects open internships (and a few
entry-level roles) from public sources only. Never LinkedIn, Indeed or Handshake.
**Re-run `schema.sql`** to add the `listings` and `job_boards` tables.

- **Company job boards.** Greenhouse and Lever publish each company's open jobs through
  a public API. Brewed watches your target companies first, then the companies where
  you know the most people (up to `MAX_BOARD_COMPANIES`). It finds a company's board by
  trying its name (a Greenhouse board must say it belongs to that company) and
  remembers the answer for `BOARD_RECHECK_DAYS`. If it picks the wrong one or misses
  one, set it in `JOB_BOARDS` in `config.py`, e.g. `{"WHOOP": "lever:whoop"}`.
- **Community lists on GitHub** (`INTERNSHIP_LISTS`): the summer internship tables
  students keep in public READMEs. Rows marked 🔒 (closed) are skipped.
- **Adzuna (optional, off).** Set `USE_ADZUNA = True` and add the `ADZUNA_APP_ID` and
  `ADZUNA_APP_KEY` secrets (free developer key). It searches your profile's roles plus
  "intern", at most `ADZUNA_MAX_CALLS` searches a day.

Only titles that say intern, internship, co-op, summer analyst, early insight,
sophomore program and the like are kept (plus new grad / entry level). The same role
on several sources becomes one listing (company + title, ignoring the year), with the
company's own board winning for the link and description. A listing is **closed** when
every source that had it was read today and none has it any more; a source that's
down never closes anything, but a listing no source has shown for
`LISTING_STALE_DAYS` is closed too. If it comes back, it reopens. Requests only ever
contain company names, your role keywords (Adzuna) and the list addresses.

**Settings** shows how many listings each source has, when they were last refreshed,
and a **Refresh now** button. In demo mode the listings are made up and nothing is
fetched.

### Internship finder: matching

Two steps, so Claude only sees listings worth its time:

1. **A free filter** (no Claude). A listing stays if:
   - **Role:** its title fits one of your roles, by keywords and synonyms, any case or
     plural ("Data Analyst" also catches analytics, business intelligence, BI and
     insights; "Machine Learning" catches AI, ML, NLP, LLM; "Sports Analytics" catches
     sports, athletics, NBA...). No roles in your profile? It uses roles that fit your
     majors and industries (Data Science + Sports, say, gives Data Science, Data
     Analyst, Machine Learning and Sports Analytics), and the Finder says so. Close
     matches (the title names the role or a synonym) come first; looser ones (a related
     word like "data" or "research", or an engineering job that only mentions AI) are
     only added when fewer than `MATCH_MIN_CANDIDATES` (50) close ones pass.
   - **Level:** it's an internship (entry-level and new grad roles only if you graduate
     before the summer).
   - **Location:** it's in one of your cities ("Boston" = "Boston, MA") or its metro
     area (Cambridge or Waltham for Boston, Arlington, VA for DC, the Bay Area for San
     Francisco), or the post only names your state, or it's remote, hybrid, "multiple
     locations" or doesn't say, when you're open to remote. Elsewhere in the state
     doesn't count (Houston isn't near Austin).
   - **Class year:** only clear mismatches are dropped: PhD/master's-only posts,
     new-grad jobs, and posts for classes 2+ years from yours. Posts that don't say are
     kept, and so are posts one year off (a sophomore sees "rising seniors" posts); the
     Finder's eligibility tag shows which is which.

   What's left gets points for fit, your industries, target companies, skills the post
   mentions and how new it is. The aim is about 50-300 listings passing, of which the
   best 50 get scored.
2. **Claude scores the best `MATCH_TOP_N` (50)** from 0 to 100 with a one-line reason,
   10 per request with `MATCH_MODEL` (Haiku). It sees your profile without your name
   and the first part of each post. Scoring 50 costs about a cent or less.

Scores are saved with a fingerprint of your profile, so each listing is scored once.
Editing your profile (roles, locations, skills, experience...) makes them stale and
they're scored again. The morning run scores up to `MATCH_AUTO_MAX` (15) new listings
by itself. Anything bigger, like the first run or a rescore after a profile change,
waits for you: the **Finder** shows how many are waiting with the estimated cost and a
**Score** button, or run `python main.py --match`, which asks before sending anything.
**Re-run `schema.sql`** to add the `listing_scores` table. In demo mode the scores are
made up and nothing is sent to Claude.

### Internship finder: people you know

Every match shows the people in your network at that company (matched by company name,
so "Fidelity Investments" finds your Fidelity contacts), warmest first, with their
warmth. Knowing someone moves a listing up: the ranking is Claude's score plus a
**boost** of 1 point per 10 warmth of your warmest connection there (at least 1), plus 1
for each other warm or hot one, up to `NETWORK_BOOST_MAX` (12). So a hot contact lifts a
listing past similar ones, but a much better fit still wins. The boost also helps those
listings reach Claude's top 50.

**Reach out first** (on a Finder card where you know someone): **Draft message**. Brewed writes a short note to your warmest connection
there (or whoever you pick) asking for a few minutes about the team. Claude
(`CHAT_MODEL`) writes it from their role, how warm you are and a summary of your last
conversation, and never invents shared history. Without a key, or in demo mode, it's a
simple template. Brewed never sends it: copy it and send it yourself (there's a button
to open their LinkedIn when it's known).

### Internship finder: the Finder page

**Finder** in the top bar lists your matches best first (Claude's score plus the
network boost). Each card has the role, company, locations, deadline (red within a
week), the score and Claude's one-line reason, who it's open to, the company's
industry, and the people you know there.

- **Who it's open to**: *Sophomore-friendly* (current freshmen or sophomores can
  apply: "rising juniors", "Class of 2029", sophomore programs),
  *Junior+*, *New grad*, *Grad students*, or *Unclear* when the post doesn't say.
- **Filters**: role, industry, location (a city also matches the rest of its state),
  who it's open to, and "only where I know someone", plus a search box.
- **Save** adds it to Applications as **Interested** (or links it to the application
  you already have for that company and role). **Dismiss** hides it. The Saved and
  Dismissed views show them again, and **Restore** brings a dismissed one back.

**In the briefing.** When there are strong new matches (score 80 or more, found in the
last 2 days, not saved or dismissed), the briefing gets a **TOP MATCHES** section with
up to 3, and the phone push says how many (just the count). A match is only announced
once. Tune it with `BRIEFING_MATCHES_MAX`, `BRIEFING_MATCH_MIN_SCORE` and
`BRIEFING_MATCH_NEW_DAYS` in `config.py`. **Re-run `schema.sql`** to add the
`listing_actions` table, the Interested status, and the columns that link applications
and briefings to listings.

### Keeping connections warm

Every real person who messages you is added to `people` automatically. Their
`last_contact_date` moves forward when they message you, when you `--done` a reply
or connection task for them, or when you log `--contacted`. Senders Claude marks
high priority start at importance 2; everyone else starts at 1, and automatic
updates never lower it.

Anyone with importance 2+ and no contact in 30+ days shows up under **RECONNECT**
with a suggested check-in line. That's at most 3 people a day, and no one repeats within a week.
To track someone who never emails you (a coffee chat from last semester),
add a row in Supabase's Table Editor (`people` table) with their name, `importance`
and an old `last_contact_date`. Thresholds are in `config.py`.

## Customizing

Everything lives in `config.py`: add a Gmail source (any Gmail search query), change
`TARGET_COMPANIES` or `TARGET_FIELDS`, or switch the model. Set `EMAIL_BRIEFING = False`
to stop the morning email (the briefing is still on the app's Today page, and the
phone push still comes).

### Colors, fonts and the look

The look is dark and quiet: near-black surfaces, 1px borders instead of shadows, one
emerald accent for the main button on each screen, and Inter for all text. It lives in
three places:

| To change | Edit | Values |
|---|---|---|
| A color anywhere (app, Brain graph, email) | `design.py` | `BG`, `SURFACE`, `BORDER`, `TEXT`, `TEXT_SECONDARY`, `ACCENT`, `DANGER`, ... |
| Warmth colors (hot to frozen) | `design.py` | `WARMTH` |
| Brain graph colors and glow | `design.py` | `GRAPH_TYPE`, `GRAPH_MUTED`, `CONNECTION`, `GRAPH_GLOW` (0 to 1) |
| Font sizes, spacing, corners | `design.py` | `TYPE`, `SPACE`, `RADIUS` |
| Streamlit's own widgets | `.streamlit/config.toml` | the `[theme]` values (each comment names its design.py value) |

`config.toml` can't read Python, so it repeats the main colors: if you change `BG`,
`SURFACE`, `TEXT`, `BORDER`, `ACCENT`, a status color or a warmth color in `design.py`,
change the matching line in `config.toml` too (`design.py` marks these "also in
config.toml"). Restart `streamlit run app.py` after editing either file.

Keep text readable: every text color should be at least 4.5:1 against the background
(check a pair at https://webaim.org/resources/contrastchecker/). Text on the accent
button is near-black (`ON_ACCENT`) because white on emerald is hard to read. Colors
never carry meaning alone: warmth, overdue and status always come with a word or icon.
