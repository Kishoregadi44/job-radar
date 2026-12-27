# AI Internship Early Alert Radar

Lightweight Python radar that polls public job feeds every 30 minutes via GitHub Actions and sends Telegram alerts for newly posted AI/ML internships.

## Setup (5 Steps)

1. **Get this repo on GitHub:** Fork or push this repository (including `seen_jobs.txt` and `.github/workflows/radar.yml`) to your GitHub account.
2. **Create a Telegram bot & get your Chat ID:** Message `@BotFather` on Telegram and run `/newbot` to obtain your `TELEGRAM_BOT_TOKEN`. Send any message to your new bot, then retrieve your `TELEGRAM_CHAT_ID` via `@userinfobot` or by checking `https://api.telegram.org/bot<TOKEN>/getUpdates`.
3. **Configure GitHub Secrets & permissions:** Go to **Settings → Secrets and variables → Actions** and add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. Then under **Settings → Actions → General → Workflow permissions**, select **Read and write permissions** so the workflow can commit updates to `seen_jobs.txt`.
4. **Trigger the workflow:** Open the **Actions** tab, select **AI Internship Early Alert Radar**, and click **Run workflow** to verify it works. It will then run automatically every 30 minutes (`*/30 * * * *`).
5. **Run locally (optional):** Run `pip install -r requirements.txt`, copy `.env.example` to `.env` (or export `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in your shell), and execute `python radar.py`. Without Telegram credentials set, alerts print to stdout cleanly without sending messages.

## Polled Sources

- **Himalayas** — Public jobs API (`https://himalayas.app/jobs/api?limit=50`)
- **Remotive** — Public remote jobs API (`https://remotive.com/api/remote-jobs?limit=50`)
- **Arbeitnow** — Public job board API (`https://www.arbeitnow.com/api/job-board-api`)
- **LinkedIn** — Public guest search endpoint for recent AI intern roles in India (gracefully skipped on HTTP 429, non-200, or timeout)

## Filtering Rules

- **AI/ML role keywords (word-boundary match on title):** `AI`, `Artificial Intelligence`, `ML`, `Machine Learning`, `GenAI`, `Gen AI`, `LLM`, `Data Science`, `Deep Learning`, `NLP`, `Computer Vision` (avoids false matches like `retail`, `chain`, or `maintenance`).
- **Entry-level / intern signal (title or job type):** `intern`, `internship`, `trainee`, `apprentice`.
- **Senior role exclusions (title):** `senior`, `sr.`, `lead`, `manager`, `director`, `principal`, `staff`, `architect`.
- **Location filter:** Allows India, Remote, Worldwide, Anywhere, and APAC; skips strictly US-only roles.
- **Deduplication:** Normalizes job URLs/IDs and records seen entries in `seen_jobs.txt` so each match alerts only once.
