"""AI Internship Early Alert Radar.

Polls free public job boards and sends instant Telegram alerts for matching
AI/ML internship and entry-level opportunities.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import html
import logging
import os
from pathlib import Path
import re
import time
from typing import Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from bs4 import BeautifulSoup
import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
SEEN_JOBS_FILE = BASE_DIR / "seen_jobs.txt"
ENV_FILE = BASE_DIR / ".env"

REQUEST_TIMEOUT = 15
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; AIInternshipRadar/1.0; "
        "+https://github.com/ai-internship-radar)"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

HIMALAYAS_URL = "https://himalayas.app/jobs/api?limit=50"
REMOTIVE_URL = "https://remotive.com/api/remote-jobs?limit=50"
ARBEITNOW_URL = "https://www.arbeitnow.com/api/job-board-api"
LINKEDIN_KEYWORDS = [
    "(AI+OR+ML+OR+GenAI+OR+LLM)+intern",
    "(Data+Science+OR+Data+Analytics+OR+Python)+intern",
    "Software+Engineer+intern",
]
LINKEDIN_LOOKBACK = "r7200"
LINKEDIN_PAGES = (0,)


def build_linkedin_urls(
    keywords_list: Iterable[str] = LINKEDIN_KEYWORDS,
    location: str = "India",
    lookback: str = LINKEDIN_LOOKBACK,
    pages: Iterable[int] = LINKEDIN_PAGES,
) -> list[str]:
    """Build paginated LinkedIn public guest search URLs."""
    return [
        (
            "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
            f"?keywords={keywords}&location={location}&f_TPR={lookback}&sortBy=DD&start={start}"
        )
        for keywords in keywords_list
        for start in pages
    ]


LINKEDIN_URLS = build_linkedin_urls()

GREENHOUSE_BOARDS: list[tuple[str, str]] = [
    ("anthropic", "Anthropic"),
    ("databricks", "Databricks"),
    ("scaleai", "Scale AI"),
    ("togetherai", "Together AI"),
    ("groww", "Groww"),
    ("stripe", "Stripe"),
    ("cloudflare", "Cloudflare"),
    ("gitlab", "GitLab"),
    ("rubrik", "Rubrik"),
    ("coinbase", "Coinbase"),
    ("mongodb", "MongoDB"),
    ("datadog", "Datadog"),
]

AI_ML_PATTERN = re.compile(
    r"\b("
    r"ai|artificial intelligence|applied ai|ai research|ai researcher|"
    r"ml|machine learning|deep learning|nlp|computer vision|"
    r"genai|gen ai|generative ai|llm|agent|ai tools|prompt|"
    r"data science|data scientist|data analytics|data analyst|data engineer|"
    r"software|software engineer|sde|full[- ]?stack|backend|frontend|web developer|python"
    r")\b",
    re.IGNORECASE,
)
INTERN_PATTERN = re.compile(
    r"\b(intern|internship|trainee|apprentice|fresher|graduate|entry[- ]?level|junior)\b",
    re.IGNORECASE,
)
SENIOR_EXCLUDE_PATTERN = re.compile(
    r"\b(senior|sr|lead|manager|director|principal|staff|architect)\b",
    re.IGNORECASE,
)

INDIA_LOCATION_PATTERN = re.compile(
    r"\b("
    r"india|"
    r"bengaluru|bangalore|hyderabad|mumbai|delhi|ncr|noida|gurgaon|gurugram|"
    r"pune|chennai|kolkata|ahmedabad|jaipur|kochi|chandigarh|"
    r"visakhapatnam|vizag|vijayawada|andhra pradesh|telangana|karnataka|"
    r"maharashtra|tamil nadu|kerala|gujarat|indore|coimbatore|bhubaneswar"
    r")\b",
    re.IGNORECASE,
)
ALLOWED_LOCATION_PATTERN = re.compile(
    r"\b("
    r"india|apac|asia[- ]pacific|worldwide|anywhere|global|international|"
    r"work from home|wfh|remote|"
    r"bengaluru|bangalore|hyderabad|mumbai|delhi|ncr|noida|gurgaon|gurugram|"
    r"pune|chennai|kolkata|ahmedabad|jaipur|kochi|chandigarh|"
    r"visakhapatnam|vizag|vijayawada|andhra pradesh|telangana|karnataka|"
    r"maharashtra|tamil nadu|kerala|gujarat|indore|coimbatore|bhubaneswar"
    r")\b",
    re.IGNORECASE,
)
US_ONLY_PATTERN = re.compile(
    r"(?:"
    r"\bunited states\b|"
    r"\busa\b|"
    r"\bu\.s\.a\.?(?=\W|$)|"
    r"\bu\.s\.?(?=\W|$)|"
    r"\bus\b|"
    r",\s*(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|"
    r"MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|"
    r"TX|UT|VT|VA|WA|WV|WI|WY|DC)\b"
    r")",
    re.IGNORECASE,
)
REMOTE_PATTERN = re.compile(r"\bremote\b", re.IGNORECASE)

BLOCKED_COMPANIES = {
    "jobs4panindia",
    "college kaksha",
    "thinknovaa",
    "xander continental",
    "zetheta",
}

TRACKING_QUERY_PARAMS = {
    "ref",
    "refid",
    "ref_src",
    "source",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "trk",
    "trkinfo",
    "trackingid",
    "position",
    "pagenum",
    "currentjobid",
    "origin",
    "eb",
}


@dataclass(frozen=True)
class Job:
    """Normalized representation of a job listing from any source."""

    title: str
    company: str
    location: str
    url: str
    source: str
    job_type: str = ""


def load_dotenv(path: Path = ENV_FILE) -> None:
    """Load simple KEY=VALUE pairs from a .env file without overriding env vars."""
    if not path.is_file():
        return

    try:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            if key and key not in os.environ:
                os.environ[key] = value
    except OSError as exc:
        logger.warning("Could not read %s: %s", path, exc)


def normalize_url(url: str) -> str:
    """Canonicalize a job URL by stripping tracking params, fragments, and trailing slashes."""
    cleaned = url.strip()
    if not cleaned:
        return ""

    parts = urlsplit(cleaned)
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    path = parts.path.rstrip("/")

    filtered_params = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=False)
        if not key.lower().startswith("utm_")
        and key.lower() not in TRACKING_QUERY_PARAMS
    ]
    filtered_params.sort()
    query = urlencode(filtered_params)

    return urlunsplit((scheme, netloc, path, query, ""))


def make_title_key(job: Job) -> str:
    """Build a normalized company::title deduplication key."""
    company = re.sub(r"\s+", " ", job.company.strip().lower())
    title = re.sub(r"\s+", " ", job.title.strip().lower())
    return f"{company}::{title}"


def is_blocked_company(company: str) -> bool:
    """Return True if company matches any blocked name (case-insensitive substring)."""
    normalized = company.strip().lower()
    if not normalized:
        return False
    return any(blocked in normalized for blocked in BLOCKED_COMPANIES)


def is_allowed_location(location: str) -> bool:
    """Allow India, Remote/WFH, Worldwide, and APAC; exclude US-only locations."""
    text = location.strip()
    if not text:
        return False

    if INDIA_LOCATION_PATTERN.search(text):
        return True

    if US_ONLY_PATTERN.search(text):
        return False

    return bool(ALLOWED_LOCATION_PATTERN.search(text))


def _matches_criteria(job: Job) -> bool:
    """Return True if a job passes AI/ML, intern, seniority, and location filters."""
    title = job.title.strip()
    if not title or not job.url.strip():
        return False

    if not AI_ML_PATTERN.search(title):
        return False

    if SENIOR_EXCLUDE_PATTERN.search(title):
        return False

    if not (
        INTERN_PATTERN.search(title) or INTERN_PATTERN.search(job.job_type)
    ):
        return False

    return is_allowed_location(job.location)


def matches_job(job: Job) -> bool:
    """Return True if a job passes role, location, and company blocklist filters."""
    return _matches_criteria(job) and not is_blocked_company(job.company)


def _join_field(value: object) -> str:
    """Safely convert a string or list field from JSON into a display string."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return ", ".join(str(item).strip() for item in value if str(item).strip())
    return ""


def fetch_himalayas(session: requests.Session) -> list[Job]:
    """Fetch remote job listings from the Himalayas public API."""
    try:
        response = session.get(HIMALAYAS_URL, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        payload = response.json()
        raw_jobs = payload.get("jobs", []) if isinstance(payload, dict) else []

        jobs: list[Job] = []
        for item in raw_jobs:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            company = str(item.get("companyName") or "Unknown").strip()
            restrictions = _join_field(item.get("locationRestrictions"))
            location = restrictions or "Worldwide"
            url = str(item.get("applicationLink") or item.get("guid") or "").strip()
            job_type = _join_field(item.get("employmentType") or item.get("type"))
            if title and url:
                jobs.append(
                    Job(
                        title=title,
                        company=company,
                        location=location,
                        url=url,
                        source="Himalayas",
                        job_type=job_type,
                    )
                )
        logger.info("Himalayas: fetched %d jobs", len(jobs))
        return jobs
    except (requests.RequestException, ValueError, TypeError) as exc:
        logger.warning("Himalayas fetch failed: %s", exc)
        return []


def fetch_remotive(session: requests.Session) -> list[Job]:
    """Fetch remote job listings from the Remotive public API."""
    try:
        response = session.get(REMOTIVE_URL, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        payload = response.json()
        raw_jobs = payload.get("jobs", []) if isinstance(payload, dict) else []

        jobs: list[Job] = []
        for item in raw_jobs:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            company = str(item.get("company_name") or "Unknown").strip()
            location = str(item.get("candidate_required_location") or "Remote").strip()
            url = str(item.get("url") or "").strip()
            job_type = _join_field(item.get("job_type"))
            if title and url:
                jobs.append(
                    Job(
                        title=title,
                        company=company,
                        location=location,
                        url=url,
                        source="Remotive",
                        job_type=job_type,
                    )
                )
        logger.info("Remotive: fetched %d jobs", len(jobs))
        return jobs
    except (requests.RequestException, ValueError, TypeError) as exc:
        logger.warning("Remotive fetch failed: %s", exc)
        return []


def fetch_arbeitnow(session: requests.Session) -> list[Job]:
    """Fetch job listings from the Arbeitnow public API."""
    try:
        response = session.get(ARBEITNOW_URL, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        payload = response.json()
        raw_jobs = payload.get("data", []) if isinstance(payload, dict) else []

        jobs: list[Job] = []
        for item in raw_jobs:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            company = str(item.get("company_name") or "Unknown").strip()
            raw_location = str(item.get("location") or "").strip()
            is_remote = bool(item.get("remote"))
            if is_remote and raw_location and not REMOTE_PATTERN.search(raw_location):
                location = f"{raw_location} (Remote)"
            elif is_remote and not raw_location:
                location = "Remote"
            else:
                location = raw_location
            url = str(item.get("url") or "").strip()
            job_type = _join_field(item.get("job_types"))
            if title and url:
                jobs.append(
                    Job(
                        title=title,
                        company=company,
                        location=location,
                        url=url,
                        source="Arbeitnow",
                        job_type=job_type,
                    )
                )
        logger.info("Arbeitnow: fetched %d jobs", len(jobs))
        return jobs
    except (requests.RequestException, ValueError, TypeError) as exc:
        logger.warning("Arbeitnow fetch failed: %s", exc)
        return []


def parse_greenhouse_payload(payload: object, company: str) -> list[Job]:
    """Parse a Greenhouse board JSON payload into Job records."""
    raw_jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
    jobs: list[Job] = []
    for item in raw_jobs:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        url = str(item.get("absolute_url") or "").strip()
        if not title or not url:
            continue
        loc_obj = item.get("location")
        location = (
            str(loc_obj.get("name") or "").strip()
            if isinstance(loc_obj, dict)
            else ""
        )
        jobs.append(
            Job(
                title=title,
                company=company,
                location=location,
                url=url,
                source="Greenhouse",
            )
        )
    return jobs


def fetch_greenhouse_jobs(
    session: requests.Session,
    boards: Iterable[tuple[str, str]] = GREENHOUSE_BOARDS,
) -> list[Job]:
    """Fetch job listings from public Greenhouse JSON boards."""
    jobs: list[Job] = []
    for board_token, company in boards:
        url = f"https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs"
        try:
            response = session.get(url, timeout=REQUEST_TIMEOUT)
            if response.status_code != 200:
                logger.warning(
                    "Greenhouse board %s returned HTTP %d; skipping.",
                    board_token,
                    response.status_code,
                )
                continue
            batch = parse_greenhouse_payload(response.json(), company)
            logger.info("Greenhouse (%s): fetched %d jobs", board_token, len(batch))
            jobs.extend(batch)
        except (requests.RequestException, ValueError, TypeError) as exc:
            logger.warning("Greenhouse board %s fetch failed: %s", board_token, exc)
    logger.info("Greenhouse: fetched %d total jobs", len(jobs))
    return jobs


def parse_linkedin_html(markup: str) -> list[Job]:
    """Parse LinkedIn public guest job search HTML into Job records."""
    soup = BeautifulSoup(markup, "html.parser")
    cards = soup.select("div.base-card")
    if not cards:
        cards = soup.select("li")

    jobs: list[Job] = []
    for card in cards:
        title_el = card.select_one("h3.base-search-card__title")
        link_el = card.select_one("a.base-card__full-link") or card.select_one("a[href]")
        if not title_el or not link_el:
            continue

        title = title_el.get_text(" ", strip=True)
        url = str(link_el.get("href") or "").strip()
        if not title or not url:
            continue

        company_el = card.select_one("h4.base-search-card__subtitle")
        location_el = card.select_one("span.job-search-card__location")
        company = company_el.get_text(" ", strip=True) if company_el else "Unknown"
        location = location_el.get_text(" ", strip=True) if location_el else "India"

        jobs.append(
            Job(
                title=title,
                company=company,
                location=location,
                url=url,
                source="LinkedIn",
            )
        )
    return jobs


def select_linkedin_queries(
    queries: list[str] = LINKEDIN_URLS,
    now: datetime | None = None,
) -> tuple[int, list[str]]:
    """Select one LinkedIn query per 15-minute UTC window."""
    if not queries:
        return 0, []
    current = now if now is not None else datetime.now(timezone.utc)
    idx = (current.minute // 15) % len(queries)
    return idx, [queries[idx]]


def fetch_linkedin(session: requests.Session) -> list[Job]:
    """Fetch recent intern listings from LinkedIn's public guest endpoints."""
    jobs: list[Job] = []
    queries = list(LINKEDIN_URLS)
    if not queries:
        return jobs

    idx, active_queries = select_linkedin_queries(queries)
    total_queries = len(queries)
    logger.info(
        "LinkedIn: running rotated query %d/%d",
        idx + 1,
        total_queries,
    )

    for offset, url in enumerate(active_queries):
        if offset > 0:
            time.sleep(5)
        try:
            response = session.get(url, timeout=REQUEST_TIMEOUT)
            if response.status_code == 429:
                logger.warning(
                    "LinkedIn query %d/%d returned HTTP 429 (rate limited); skipping.",
                    idx + 1,
                    total_queries,
                )
                continue
            if response.status_code != 200:
                logger.warning(
                    "LinkedIn query %d/%d returned HTTP %d; skipping.",
                    idx + 1,
                    total_queries,
                    response.status_code,
                )
                continue

            batch = parse_linkedin_html(response.text)
            logger.info(
                "LinkedIn query %d/%d: fetched %d jobs",
                idx + 1,
                total_queries,
                len(batch),
            )
            jobs.extend(batch)
        except requests.RequestException as exc:
            logger.warning(
                "LinkedIn query %d/%d fetch failed: %s",
                idx + 1,
                total_queries,
                exc,
            )

    logger.info("LinkedIn: fetched %d total jobs", len(jobs))
    return jobs


def load_seen_jobs(path: Path = SEEN_JOBS_FILE) -> set[str]:
    """Load seen normalized job keys from disk, creating the file if missing."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        return set()

    return {
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }


def save_seen_jobs(seen: Iterable[str], path: Path = SEEN_JOBS_FILE) -> None:
    """Persist sorted, deduplicated job keys to disk."""
    unique_keys = sorted({key.strip() for key in seen if key.strip()})
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join(unique_keys) + ("\n" if unique_keys else "")
    path.write_text(content, encoding="utf-8")


def format_telegram_message(job: Job) -> str:
    """Format a job alert as safe HTML for Telegram's sendMessage API."""
    title = html.escape(job.title)
    company = html.escape(job.company)
    location = html.escape(job.location)
    source = html.escape(job.source)
    url = html.escape(job.url, quote=True)
    return (
        "<b>AI Internship Alert</b>\n\n"
        f"<b>Title:</b> {title}\n"
        f"<b>Company:</b> {company}\n"
        f"<b>Location:</b> {location}\n"
        f"<b>Source:</b> {source}\n"
        f'<b>Link:</b> <a href="{url}">{url}</a>'
    )


def send_telegram_alert(
    job: Job,
    bot_token: str,
    chat_id: str,
    session: requests.Session | None = None,
) -> bool:
    """Send a single job alert via Telegram Bot API. Return True on success."""
    endpoint = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": format_telegram_message(job),
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    client = session or requests.Session()
    try:
        response = client.post(endpoint, json=payload, timeout=REQUEST_TIMEOUT)
        if response.status_code != 200:
            logger.error(
                "Telegram API error (HTTP %d): %s",
                response.status_code,
                response.text[:300],
            )
            return False
        data = response.json()
        if not isinstance(data, dict) or not data.get("ok"):
            logger.error("Telegram API returned non-ok payload: %s", data)
            return False
        return True
    except (requests.RequestException, ValueError) as exc:
        logger.error("Failed to send Telegram alert for %s: %s", job.url, exc)
        return False


def print_dry_run_alert(job: Job) -> None:
    """Print a matched job alert cleanly to stdout."""
    print(
        "\n".join(
            [
                "--- AI Internship Alert (Dry Run) ---",
                f"Title:    {job.title}",
                f"Company:  {job.company}",
                f"Location: {job.location}",
                f"Source:   {job.source}",
                f"Link:     {job.url}",
                "-------------------------------------",
            ]
        )
    )


def run_radar(
    seen_file: Path = SEEN_JOBS_FILE,
    dry_run: bool = False,
) -> int:
    """Poll all sources, filter new matches, send alerts, and update seen jobs."""
    load_dotenv()

    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    telegram_configured = bool(bot_token and chat_id)

    if not dry_run and not telegram_configured:
        logger.warning(
            "TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is not set; "
            "running in dry-run mode (alerts printed to stdout, not marked seen)."
        )
        dry_run = True

    seen = load_seen_jobs(seen_file)
    sources = [
        ("Himalayas", fetch_himalayas),
        ("Remotive", fetch_remotive),
        ("Arbeitnow", fetch_arbeitnow),
        ("Greenhouse", fetch_greenhouse_jobs),
        ("LinkedIn", fetch_linkedin),
    ]
    source_stats: dict[str, dict[str, int]] = {
        name: {
            "fetched": 0,
            "matched": 0,
            "blocked": 0,
            "duplicate": 0,
            "sent": 0,
        }
        for name, _ in sources
    }

    with requests.Session() as session:
        session.headers.update(DEFAULT_HEADERS)
        new_matches: list[tuple[str, str, str, Job]] = []
        run_keys: set[str] = set()

        for source_name, fetcher in sources:
            jobs = fetcher(session)
            stats = source_stats[source_name]
            stats["fetched"] = len(jobs)

            for job in jobs:
                if not _matches_criteria(job):
                    continue
                if is_blocked_company(job.company):
                    stats["blocked"] += 1
                    continue
                stats["matched"] += 1
                url_key = normalize_url(job.url)
                title_key = make_title_key(job)
                if (
                    not url_key
                    or url_key in seen
                    or title_key in seen
                    or url_key in run_keys
                    or title_key in run_keys
                ):
                    stats["duplicate"] += 1
                    continue
                run_keys.add(url_key)
                run_keys.add(title_key)
                new_matches.append((source_name, url_key, title_key, job))

        for source_name, url_key, title_key, job in new_matches:
            if dry_run:
                print_dry_run_alert(job)
                source_stats[source_name]["sent"] += 1
            elif send_telegram_alert(job, bot_token, chat_id, session=session):
                seen.add(url_key)
                seen.add(title_key)
                source_stats[source_name]["sent"] += 1

    if not dry_run:
        save_seen_jobs(seen, seen_file)

    totals = {
        key: sum(s[key] for s in source_stats.values())
        for key in ("fetched", "matched", "blocked", "duplicate", "sent")
    }
    logger.info("source | fetched | matched | blocked | duplicate | sent")
    for source_name, s in source_stats.items():
        logger.info(
            "%s | %d | %d | %d | %d | %d",
            source_name,
            s["fetched"],
            s["matched"],
            s["blocked"],
            s["duplicate"],
            s["sent"],
        )
    logger.info(
        "TOTAL | %d | %d | %d | %d | %d",
        totals["fetched"],
        totals["matched"],
        totals["blocked"],
        totals["duplicate"],
        totals["sent"],
    )
    logger.info(
        "Scan complete: %d fetched, %d new matches, %d %s.",
        totals["fetched"],
        len(new_matches),
        totals["sent"],
        "printed (dry-run)" if dry_run else "sent to Telegram",
    )
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Poll public job boards and alert Telegram on new AI internships."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print matches to stdout instead of sending Telegram messages.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    args = parse_args(argv)
    return run_radar(dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
