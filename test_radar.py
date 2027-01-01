"""Unit tests for AI Internship Early Alert Radar."""

from datetime import datetime, timezone

import radar


def _make_job(
    title: str = "AI Intern",
    company: str = "Acme AI",
    location: str = "India",
    url: str = "https://example.com/jobs/1",
    source: str = "LinkedIn",
    job_type: str = "",
) -> radar.Job:
    return radar.Job(
        title=title,
        company=company,
        location=location,
        url=url,
        source=source,
        job_type=job_type,
    )


def test_is_allowed_location() -> None:
    assert radar.is_allowed_location("India") is True
    assert radar.is_allowed_location("Vizag") is True
    assert radar.is_allowed_location("Visakhapatnam, Andhra Pradesh") is True
    assert radar.is_allowed_location("WFH") is True
    assert radar.is_allowed_location("Work from Home") is True
    assert radar.is_allowed_location("United States, Global") is False
    assert radar.is_allowed_location("Remote (US)") is False
    assert radar.is_allowed_location("New York, NY") is False


def test_matches_job_roles_and_seniority() -> None:
    assert radar.matches_job(_make_job(title="AI Intern")) is True
    assert radar.matches_job(_make_job(title="Machine Learning Trainee")) is True
    assert radar.matches_job(_make_job(title="Data Analytics Intern")) is True
    assert radar.matches_job(_make_job(title="Software Engineer Intern")) is True
    assert radar.matches_job(_make_job(title="SDE Fresher")) is True

    assert radar.matches_job(_make_job(title="Senior AI Intern")) is False
    assert radar.matches_job(_make_job(title="Sr. ML Engineer Intern")) is False
    assert radar.matches_job(_make_job(title="Lead Data Scientist Intern")) is False
    assert radar.matches_job(_make_job(title="AI Engineering Manager")) is False
    assert radar.matches_job(_make_job(title="Retail Intern")) is False


def test_normalize_url_strips_tracking_params() -> None:
    url_a = "https://in.LinkedIn.com/jobs/view/ai-intern-123/?utm_source=x&trackingId=abc&refId=99#top"
    url_b = "https://in.linkedin.com/jobs/view/ai-intern-123?position=2&pageNum=0"
    assert radar.normalize_url(url_a) == radar.normalize_url(url_b)


def test_make_title_key_deduplicates_reposts() -> None:
    repost_1 = _make_job(
        title="GenAI Intern",
        company="Acme Labs",
        url="https://in.linkedin.com/jobs/view/1001",
    )
    repost_2 = _make_job(
        title="  genai   intern ",
        company="  ACME   Labs ",
        url="https://in.linkedin.com/jobs/view/9999",
    )
    assert radar.make_title_key(repost_1) == "acme labs::genai intern"
    assert radar.make_title_key(repost_1) == radar.make_title_key(repost_2)


def test_blocked_companies_filter() -> None:
    assert radar.is_blocked_company("Jobs4PanIndia Pvt Ltd") is True
    assert radar.is_blocked_company("college kaksha") is True
    assert radar.is_blocked_company("ThinkNovaa Technologies") is True
    assert radar.is_blocked_company("XANDER CONTINENTAL") is True
    assert radar.is_blocked_company("Zetheta Algorithms") is True
    assert radar.is_blocked_company("Acme AI Labs") is False
    assert radar.matches_job(_make_job(company="ThinkNovaa Technologies")) is False


def test_parse_greenhouse_payload() -> None:
    payload = {
        "jobs": [
            {
                "title": "AI Research Intern",
                "location": {"name": "Bengaluru, India"},
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/123",
            },
            {
                "title": "ML Intern",
                "location": None,
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/456",
            },
            {
                "title": "Data Science Intern",
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/789",
            },
            {
                "title": "Missing URL Intern",
                "location": {"name": "Remote"},
            },
        ]
    }
    jobs = radar.parse_greenhouse_payload(payload, "Acme AI")
    assert len(jobs) == 3
    assert jobs[0] == radar.Job(
        title="AI Research Intern",
        company="Acme AI",
        location="Bengaluru, India",
        url="https://boards.greenhouse.io/acme/jobs/123",
        source="Greenhouse",
    )
    assert jobs[1].location == ""
    assert jobs[2].location == ""


def test_build_linkedin_urls_pagination_and_lookback() -> None:
    urls = radar.build_linkedin_urls()
    assert len(urls) == 3
    assert all("f_TPR=r7200" in url for url in urls)
    assert all("f_TPR=r86400" not in url for url in urls)
    assert all("start=0" in url for url in urls)
    assert urls == radar.LINKEDIN_URLS


def test_select_linkedin_query_rotation() -> None:
    queries = radar.build_linkedin_urls()
    for minute, expected_idx in [(0, 0), (14, 0), (15, 1), (30, 2), (45, 0)]:
        now = datetime(2027, 1, 1, 12, minute, tzinfo=timezone.utc)
        idx, active = radar.select_linkedin_queries(queries, now=now)
        assert idx == expected_idx
        assert len(active) == 1
        assert active[0] == queries[expected_idx]
