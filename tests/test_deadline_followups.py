import json
from dataclasses import replace
from datetime import date, timedelta

import pytest

from gradwindow import deadline_followups as followups
from gradwindow.content import content_fingerprint
from gradwindow.http_client import FetchedPage

URL = "https://apply.example.edu/deadlines"
TODAY = date(2027, 1, 1)
SCHOOLS = [{"universityId": "school", "lastSubmissionDay": "2027-01-08"}]
TEXT = "Fall 2027 deadline: January 8, 2027"


@pytest.fixture(autouse=True)
def directory(monkeypatch):
    school = {"id": "school", "officialDomains": ["example.edu"]}
    monkeypatch.setattr(followups, "read_json", lambda path: {"universities": [school]})


def record(url=URL, label="one"):
    return {
        "id": label,
        "universityId": "school",
        "intake": "Fall 2027",
        "closesAt": "2027-01-08",
        "sourceUrl": url,
        "evidence": [{"sourceUrl": url, "excerpt": TEXT}],
    }


def page(url, text=TEXT):
    return FetchedPage(text, b"", url, 200, "text/html", "utf-8", len(text), False)


@pytest.mark.parametrize(
    ("quote", "body", "status"),
    [
        ("Hasta el 8 de enero de 2027", "Hasta el 8 de enero de 2027", "matched"),
        ("18 de enero de 2027", "18 de enero de 2027", "needs-review"),
        ("8 de enero de 2026", "8 de enero de 2026", "needs-review"),
        ("January 8, 2027.", "January 8, 2027 .", "matched"),
        ("January 8, 2027.", "January 8, 2027 .5", "needs-review"),
    ],
)
def test_explicit_date_and_sentence_boundaries(quote, body, status):
    row = record()
    row["evidence"][0]["excerpt"] = quote
    report = followups.build_followups(
        [row], SCHOOLS, {}, TODAY, lambda link: page(link, body)
    )
    assert report["sources"][0]["status"] == status


def test_application_banner_remains_bound_to_the_reviewed_portal():
    portal = f"<section>{TEXT}</section><main>Sign in</main>"

    def check(body, old=None):
        return followups.build_followups(
            [record()],
            SCHOOLS,
            old or {},
            TODAY + timedelta(days=7 if old else 0),
            lambda link: page(link, body),
        )

    matched = check(portal)
    assert matched["sources"][0]["status"] == "matched"
    for change in (
        portal.replace("January 8", "January 9"),
        portal.replace("<section>", "<section hidden>"),
        portal.replace("<section>", "<section aria-hidden='true'>"),
        portal.replace("</section>", "</section><nav>Archive</nav>"),
        portal.replace("section", "footer"),
        portal.replace("Sign in", "Fall 2028"),
    ):
        assert check(change)["needsReview"] == 1
    changed = check(portal.replace("Sign in", "Applications suspended"), matched)
    assert changed["sources"][0]["reason"] == "page-changed"


def test_access_denied_is_not_an_evidence_change():
    def blocked(url):
        raise followups.FetchFailure("blocked", kind="blocked", status_code=403)

    report = followups.build_followups([record()], SCHOOLS, {}, TODAY, blocked)
    assert report["unavailable"] == 1
    assert report["sources"][0]["lastError"] == "http-403"
    assert report["needsReview"] == 0


def test_one_fetch_per_page_weekly_preserves_reviewed_data():
    rows = [record(label="two"), record()]
    calls = []

    def fetch(url):
        calls.append(url)
        return page(url, f"<nav>{len(calls)}</nav><main>{TEXT}</main>")

    first = followups.build_followups(rows, SCHOOLS, {}, TODAY, fetch)
    saved = json.dumps(first)
    source = first["sources"][0]
    assert source["deadlineIds"] == ["one", "two"]
    assert source["baselineHash"] == content_fingerprint(TEXT)
    assert source["status"] == "matched"
    for offset in (6, 7):
        report = followups.build_followups(
            rows[::-1], SCHOOLS, first, TODAY + timedelta(days=offset), fetch
        )
        assert report["checked"] == int(offset == 7)
        assert report["sources"][0]["status"] == "matched"
    assert calls == [URL, URL]
    assert json.dumps(first) == saved
    assert rows == [record(label="two"), record()]


@pytest.mark.parametrize(
    ("quote", "body", "url"),
    [
        ("January 8, 2027", TEXT, URL + "/other"),
        ("January 8", TEXT, URL),
        ("Other deadline: January 8, 2027", TEXT, URL),
        ("8 January 2027", TEXT + ". 18 January 2027.", URL),
    ],
)
def test_all_records_need_literal_dated_proof_from_the_same_source(quote, body, url):
    row = record(label="two")
    row["evidence"] = [{"sourceUrl": url, "excerpt": quote}]
    report = followups.build_followups(
        [record(), row], SCHOOLS, {}, TODAY, lambda link: page(link, body)
    )
    assert report["needsReview"] == 1
    assert report["sources"][0]["reason"] == "evidence-mismatch"
    assert "baselineHash" not in report["sources"][0]


def test_new_cycle_blocks_first_baseline_and_review_survives_retry():
    report = {}
    for offset, text in [(0, TEXT + ". Fall 2028 admissions"), (7, ""), (8, TEXT)]:
        report = followups.build_followups(
            [record()],
            SCHOOLS if offset <= 7 else [],
            report,
            TODAY + timedelta(days=offset),
            lambda url, body=text: page(url, body),
        )
        assert report["checked"] == report["needsReview"] == 1
        assert report["unavailable"] == int(offset == 7)
        assert report["sources"][0]["reason"] == "new-cycle"
        assert "baselineHash" not in report["sources"][0]


def test_changed_content_never_replaces_a_baseline_even_after_reversion():
    report = followups.build_followups([record()], SCHOOLS, {}, TODAY, page)
    for offset, text in [(7, TEXT + ". New restrictions."), (14, TEXT)]:
        report = followups.build_followups(
            [record()],
            SCHOOLS if offset == 7 else [],
            report,
            TODAY + timedelta(days=offset),
            lambda url, body=text: page(url, body),
        )
        source = report["sources"][0]
        assert source["reason"] == "page-changed"
        assert source["baselineHash"] == content_fingerprint(TEXT)
        assert report["checked"] == report["needsReview"] == 1


def test_changed_review_scope_cannot_reuse_a_match_or_silently_rebaseline():
    report = followups.build_followups([record()], SCHOOLS, {}, TODAY, page)
    rows = [record(), record(label="new-course")]
    deferred = followups.build_followups(rows, SCHOOLS, report, TODAY, page, limit=0)
    assert deferred["checked"] == 0
    assert deferred["deferred"] == 1
    assert deferred["sources"][0]["status"] == "pending"
    report = followups.build_followups(
        rows, SCHOOLS, deferred, TODAY, lambda url: page(url, TEXT + ". Added course.")
    )
    assert report["needsReview"] == 1
    assert report["sources"][0]["baselineHash"] == content_fingerprint(TEXT)


@pytest.mark.parametrize(
    "invalid",
    [
        {"status_code": 206},
        {"truncated": True},
        {"final_url": URL + "/"},
        {"body": "<script>ignored</script>"},
        None,
    ],
)
def test_incomplete_or_failed_response_retries_next_day(invalid):
    def fail(url):
        if invalid is None:
            raise TimeoutError()
        return replace(page(url), **invalid)

    report = followups.build_followups([record()], SCHOOLS, {}, TODAY, fail)
    assert report["unavailable"] == 1
    assert "baselineHash" not in report["sources"][0]
    retry = followups.build_followups(
        [record()], SCHOOLS, report, TODAY + timedelta(days=1), page
    )
    assert retry["checked"] == 1
    assert retry["unavailable"] == 0
    assert retry["sources"][0]["status"] == "matched"


def test_never_fetch_untrusted_links():
    rows = [
        record(url)
        for url in (
            "http://example.edu",
            "https://example.edu.fake.org",
            "https://user@example.edu",
            "https://:pass@example.edu",
        )
    ]
    calls = []
    result = followups.build_followups(rows, SCHOOLS, {}, TODAY, calls.append)
    assert calls == []
    assert result["unavailable"] == len(rows)


def test_budget_prioritises_earliest_last_day_rotates_and_retires():
    earlier = {**record(URL + "/early", "early"), "deadlineSemantics": "before"}
    rows = [record(), earlier, {**record(URL + "/other"), "universityId": "other"}]
    report = followups.build_followups(rows, SCHOOLS, {}, TODAY, page, limit=1)
    assert (report["due"], report["checked"], report["deferred"]) == (2, 1, 1)
    late, early = report["sources"]
    assert late["status"] == "pending"
    assert early["status"] == "matched"
    assert early["lastSubmissionDay"] == "2027-01-07"
    report = followups.build_followups(
        rows, SCHOOLS, report, TODAY + timedelta(days=1), page, limit=1
    )
    assert report["sources"][0]["status"] == "matched"
    for offset, count in [(36, 2), (37, 1), (38, 0)]:
        report = followups.build_followups(
            rows, [], report, TODAY + timedelta(days=offset), page
        )
        assert len(report["sources"]) == count
