# DomainBridge

**DomainBridge helps people explore possible paths into tech and build a learning plan that fits their circumstances.** It is designed for learners who may be unsure what to pursue, have limited time or equipment, or need recommendations that respect their budget, connectivity, and preferred way of learning.

The project includes a chat-first browser app and an alternate Streamlit interface. It runs without API keys in rule-based mode; optional services add model-assisted language understanding, live video discovery, speech recognition, and Telegram notifications.

## Contents

- [What’s implemented](#whats-implemented)
- [Supported domains](#supported-domains)
- [Run locally](#run-locally)
- [Configuration and optional services](#configuration-and-optional-services)
- [How the main flows work](#how-the-main-flows-work)
- [Community and Telegram](#community-and-telegram)
- [Data, privacy, and hosting](#data-privacy-and-hosting)
- [Tests and setup checks](#tests-and-setup-checks)
- [Roadmap: intended, not yet implemented](#roadmap-intended-not-yet-implemented)
- [Reviewing and extending domain packs](#reviewing-and-extending-domain-packs)
- [Project layout](#project-layout)

## What’s implemented

- **Conversational exploration:** learners can describe interests and life or work experiences in their own words. The guide asks follow-up questions before suggesting directions; it does not infer a career solely from a person’s background. Guided cards are optional and can use conversation context.
- **Constraint-aware learning plans:** once a learner chooses or confirms a direction, the planner arranges relevant skills, prerequisite order, estimated effort, and a study rhythm using the learner’s stated time, budget, device, connectivity, and learning preferences. Estimates are guidance, not promises of employment or completion dates.
- **Actionable learning resources:** domain packs contain curated links. When configured, YouTube Data API results can provide direct video links; returned recommendations are filtered to 5–15 minutes. If live search is unavailable or finds no suitable result, the app keeps curated links and YouTube search links as fallbacks. Live results are not expert-reviewed and links may change; the six newest packs and their resources are explicitly provisional.
- **Plan and calendar exports:** download a plan as Markdown (suitable for opening in VS Code) or download an `.ics` calendar file for import into calendar apps. Scheduled events include reminders/alarms where the calendar client supports them.
- **Progress tracking:** signed-in members can log study time and mark the next plan step complete. The dashboard summarizes credited plan hours, overall and per-step completion, weekly minutes, streak, and pace. A short baseline skill check records the learner’s self-reported level and updates estimates; it is **not** a validated exam.
- **Community:** discover listed communities and optionally create a DomainBridge member profile using a nickname and PIN. Members can choose whether to be discoverable for study-buddy matching. Telegram group membership is a separate, explicit action: linking the bot does not automatically add a person to a group.
- **Voice:** record spoken answers through the browser (microphone permission and a working connection are required) and optionally hear spoken replies. Speech playback and recording stop one another so they do not overlap.
- **Telegram companion:** linked members can receive study-buddy invitations, reminders, and group prompts. Telegram is an optional notification companion, not a second chat interface.
- **Alternate interface:** `app_streamlit.py` provides a Streamlit UI in addition to the standard HTML/CSS/JavaScript frontend served by FastAPI. No frontend build or npm step is required.

### Supported domains

There are 16 data packs under `data/packs/`:

1. Data analytics
2. Data science
3. AI engineering
4. Web frontend development
5. Web backend development
6. UI/UX design
7. Graphic design
8. Cybersecurity
9. DevOps and cloud
10. Digital marketing
11. Video editing
12. Product management
13. Business analysis
14. Technical writing
15. Software QA and testing
16. No-code workflow automation

**Pack quality status:** all packs should be treated as provisional until reviewed by practitioners and supported by current, independent evidence. The six added packs are explicitly marked as provisional. Skills, estimated hours, links, and role requirements are not certified job-market facts.

## Run locally

Python 3.12 or newer is required. From the project root:

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
# Optional, only needed for JavaScript-rendered public pages:
playwright install chromium
cp .env.example .env
uvicorn frontend.server:app --reload --host 0.0.0.0 --port 8000
```

### Windows PowerShell

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
# Optional, only needed for JavaScript-rendered public pages:
python -m playwright install chromium
Copy-Item .env.example .env
python -m uvicorn frontend.server:app --reload --host 127.0.0.1 --port 8000
```

Open <http://localhost:8000>. The app works without API keys in rule-based mode. Do not commit `.env`; it contains local configuration and may contain secrets.

To run the alternate interface instead:

```bash
streamlit run app_streamlit.py
```

## Configuration and optional services

Settings are read from environment variables and, when available, a `.env` file in the project directory. Start with `.env.example`.

| Setting | Needed for | Notes |
|---|---|---|
| `GROQ_API_KEY` | Model-assisted understanding and speech-to-text | Optional. Without it, rule-based understanding is used. Keep the key on the server; never put it in browser code or commit it. |
| `YOUTUBE_API_KEY` | Live YouTube video discovery | Optional. Without it, curated resources and YouTube search links remain available. API quota is guarded and results are cached. |
| `TELEGRAM_BOT_TOKEN` | Telegram companion | Optional. Create a bot with Telegram’s BotFather and configure its username as shown in `.env.example`. |
| `DATABASE_URL` | Hosted PostgreSQL storage | Optional. Set to a Neon or Supabase PostgreSQL connection URL; when present it takes precedence over `DB_PATH`. See [hosted database setup](docs/DATABASE_SETUP.md). |
| `DB_PATH` | Local SQLite database location | Defaults to `runs/domainbridge.db`; used when `DATABASE_URL` is blank. |
| `DEFAULT_TZ` | Default timezone | Defaults to `Africa/Lagos`; use an IANA timezone name. |
| `LLM_DAILY_BUDGET`, `GROQ_DAILY_LIMIT` | Model call limits | Bound model usage; review `.env.example` and `core/config.py` for additional tuning options. |

**Microphone access:** allow microphone permission in the browser. Voice input also requires `GROQ_API_KEY` and a supported Groq speech model. Availability and quota depend on the configured provider account. Browser speech output uses text-to-speech and may vary by browser and operating system.

Run the optional provider and data checks with:

```bash
python check_setup.py
```

The check reports passed, failed, warning, and skipped integrations. Checks that make real provider calls require the corresponding key and may consume provider quota.

## How the main flows work

### Explore and plan

1. Start with a goal in your own words, or share something you enjoy, have done, or are curious about.
2. If the goal is unclear, the guide follows up conversationally. Optional guided prompts build on what you already said.
3. Review any suggested directions and choose one to explore; recommendations are not commitments.
4. Answer planning questions, correct assumptions, and review the resulting skills, timing, risks, and resources.

### Use the quick actions

After a plan is available, the menu supports **Show my plan**, **Download my plan**, **My progress**, **Add to my calendar**, **More ways to learn**, **Community**, **Weekly check-in**, and **Correct something**. The chat remains the main workspace; plan and context panels can be opened or collapsed.

### Track progress

Progress is private to a nickname-and-PIN member profile. Sign in or create a profile to save study logs and completed steps. The dashboard’s percentages represent progress against the current plan and logged activity; the skill baseline is self-reported. It should not be interpreted as a standardized competency score.

### Find resources

Curated pack resources are available without an API key. With `YOUTUBE_API_KEY`, the Scout can search live videos, filter for 5–15-minute durations, and score returned candidates for relevance. The search is subject to YouTube quota and network availability. Live results are labelled unreviewed; their direct links and continued availability are not guaranteed. Other social-platform links are searches, not individually vetted recommendations.

## Community and Telegram

`data/community.json` contains the community directory and configured home-group links. Review the entries and add only groups that you trust, with a working invite URL and appropriate moderation.

The web community is opt-in. Joining uses a nickname and PIN; no email or phone is required by the app. Read the consent and visibility prompts carefully. The community directory shares only the member’s nickname, goal, weekly hours, and study-time details; an optional note is shown only after both matched members accept. A Telegram link code is created from the web app and sent by the member to the bot; it expires. To join a Telegram group, the member must follow the group invite themselves—bot linking is **not** automatic group enrollment.

To run the optional Telegram companion:

1. Create a bot with `@BotFather` and add its token and username to `.env`.
2. Configure the community group and bot permissions using [`docs/TELEGRAM_COMMUNITY_SETUP.md`](docs/TELEGRAM_COMMUNITY_SETUP.md).
3. Run the web app and, in a second terminal on the same machine, run:
   ```bash
   python run_telegram.py
   ```
4. A member can link the bot from the web community. `/stop` disables notifications.

Both processes use the configured database (SQLite locally, or PostgreSQL when `DATABASE_URL` is set). Keep the bot token private. WhatsApp integration is not included.

## Data, privacy, and hosting

- SQLite remains the local default (`runs/domainbridge.db`). Set `DATABASE_URL` to use hosted PostgreSQL for sessions, profiles, study logs, reminders, and community data; the database schema is initialized at app startup.
- Back up the database regularly and limit access to the server and `.env`. Use test data until you have reviewed privacy, security, consent, moderation, and data-retention practices for your intended audience. Hosted database setup is documented in [docs/DATABASE_SETUP.md](docs/DATABASE_SETUP.md).
- **Do not rely on an ephemeral filesystem for persistent learner data.** Use the hosted PostgreSQL option for web services with disposable local disks, and configure provider backups/retention.
- Keep a single Uvicorn worker with the current in-memory web-session map. Multiple workers or replicas need shared session state and a deployment review first.

Example local production-style command (place a reverse proxy with HTTPS in front when publicly hosting):

```bash
uvicorn frontend.server:app --host 127.0.0.1 --port 8000
```

## Tests and setup checks

```bash
python -m pytest -q tests
node --check frontend/static/app.js
```

The test suite covers conversation and discovery behavior, pathways and pack validation, progress and exports, API behavior, voice controls, community and Telegram flows, and mocked live-resource integration. Tests do not prove that third-party services or every external resource URL is currently reachable; use `python check_setup.py` with your own optional credentials for live integration checks.

## Roadmap: intended, not yet implemented

### Retrieval-augmented domain knowledge — early implementation

A SQLite knowledge base supports local lexical retrieval from human-approved public pages; when `DATABASE_URL` is configured, that review library also lives in hosted PostgreSQL. Learner knowledge questions can be answered from retrieved excerpts with citations through the configured model provider; if retrieval has no approved match, the guide declines to guess. The retriever is an early keyword matcher, not semantic/BM25 ranking or a fact checker. Intake is operator-driven and page-by-page; social-platform APIs, broad crawling, domain/skill filtering, embeddings, and automated source-quality scoring remain future work. Curated JSON packs remain the source of truth for pathway decisions. Retrieved material complements, not silently rewrites, those packs.

### Other planned work

- Have practitioners review all packs, calibrate learning-hour estimates, and add current job-posting evidence.
- Validate curated resource links periodically and improve backup, retention, and persistent database options for hosted deployments.
- Expand tested domain coverage and improve resource matching without presenting unreviewed recommendations as verified.

## Reviewing and extending domain packs

Each JSON file in `data/packs/` describes a domain’s sources, facts, skills, prerequisites, role requirements, and resources. Validate packs with the test suite or:

```bash
python -m pytest -q tests/test_multidomain.py
```

To draft a new pack:

```bash
python tools/draft_pack.py "Mobile app development (Flutter)" mobile_flutter
```

Drafts are written to a draft location and are not loaded as active packs until reviewed and moved into `data/packs/`. Before treating a pack as authoritative, have relevant practitioners review its facts and skills, collect independent and current evidence, check all URLs, and update its review status honestly.

## Public knowledge review

Public-source intake uses BeautifulSoup for static HTML and Playwright for optional JavaScript-rendered pages. Sources are manually submitted, checked against robots.txt, and remain pending until a human reviews and approves them. Learner knowledge questions use retrieved excerpts with citations; if no approved source matches, the guide declines to guess. See [the public knowledge review guide](docs/PUBLIC_KNOWLEDGE_REVIEW.md) for setup, safe intake, and limitations.
## Project layout

```text
frontend/                 FastAPI adapter and standard HTML/CSS/JavaScript interface
app_streamlit.py          Alternate Streamlit interface
build.py                  Application and agent wiring
core/engine.py            Conversation flow and quick-action routing
core/discovery.py         Interest discovery and contextual prompts
core/pathway.py           Pathway and resource selection
core/live_resources.py    Optional YouTube Data API discovery
core/progress.py          Progress calculations
core/storage.py           SQLite persistence
core/schedule.py          Calendar schedule and .ics export
core/voice.py             Speech transcription and speech output
core/agents.py            Guide, Planner, Scout, Verifier, and Coach logic
core/community.py         Membership and study-buddy features
channels/telegram.py      Optional Telegram companion

data/packs/*.json         16 provisional domain packs
data/community.json       Community directory and home-group configuration
docs/                     Setup guides
tests/                    Automated tests
tools/                    Pack and community setup utilities
```
