# Job Radar — AI & Software Internship Alert Pipeline

Zero-cost serverless job monitor that polls 4 public job feeds every 30 minutes via GitHub Actions and delivers deduplicated Telegram alerts for entry-level AI/ML, Data, and Software roles.
Built with strict regex filtering, dual-key idempotency, rate-limit resilience, and CI-gated `pytest` verification.

## Architecture Flow

```mermaid
flowchart LR
    A["GitHub Actions\n(cron */30 * * * *)"] --> B["pytest -v\n(unit test gate)"]
    B --> C["radar.py\n(multi-source fetch)"]
    C --> D["Filter & Dual-Key Dedup\n(regex + blocked list +\nURL & company::title)"]
    D --> E["Telegram Bot API\n(new alerts)"]
    D --> F["seen_jobs.txt\n(git commit & push)"]
```

## Key Engineering Highlights

- **Dual-key idempotency:** Deduplicates every posting using both `normalize_url` (strips tracking params, fragments, and trailing slashes) and a normalized `company::title` key so reposts with new job IDs are never alerted twice. Keys are persisted to `seen_jobs.txt` only after a successful Telegram send.
- **Rate-limit resilience & backoff:** Polls LinkedIn's public guest search across 3 targeted 24-hour queries (`f_TPR=r86400`) with inter-request sleeps, timeouts, and per-source error isolation so HTTP 429s or transient failures never block other feeds.
- **Strict location & quality guards:** Prioritizes India (including major cities/states) and WFH/Remote roles while blocking strictly US-only postings even when paired with vague labels like `"Global"`. Filters out senior titles and known low-signal reposters via `BLOCKED_COMPANIES`.
- **CI-gated automation:** Every workflow run executes `pytest -v` before running `radar.py`, preventing broken filtering or deduplication logic from spamming Telegram.
- **Zero-cost observability:** Emits a concise per-source summary (`source | fetched | matched | blocked | duplicate | sent`) at the end of every run.

## Polled Sources

- **Himalayas** — Public jobs API (`https://himalayas.app/jobs/api?limit=50`)
- **Remotive** — Public remote jobs API (`https://remotive.com/api/remote-jobs?limit=50`)
- **Arbeitnow** — Public job board API (`https://www.arbeitnow.com/api/job-board-api`)
- **LinkedIn** — Public guest search endpoint across 3 24-hour India queries (`AI/ML/GenAI/LLM`, `Data Science/Analytics/Python`, `Software Engineer`)

## Setup & Local Usage

### 1. Local Setup

```bash
pip install -r requirements.txt
cp .env.example .env
```

Set `TELEGRAM_BOT_TOKEN` (from `@BotFather`) and `TELEGRAM_CHAT_ID` (from `@userinfobot` or the Bot API `getUpdates` endpoint) in `.env` or your shell environment.

### 2. Run Tests & Dry-Run

```bash
# Run unit tests
pytest -v

# Preview matching jobs without sending Telegram messages or modifying seen_jobs.txt
python radar.py --dry-run

# Live run (sends alerts and updates seen_jobs.txt)
python radar.py
```

### 3. GitHub Actions Automation

1. Add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` under **Settings → Secrets and variables → Actions**.
2. Enable **Read and write permissions** under **Settings → Actions → General → Workflow permissions** so the bot can commit updates to `seen_jobs.txt`.
3. Trigger **AI Internship Early Alert Radar** manually via **Actions → Run workflow** to verify; subsequent runs execute automatically every 30 minutes.
