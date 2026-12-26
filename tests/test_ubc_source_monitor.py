from __future__ import annotations

import hashlib

import pytest

from gradwindow import monitor, source_monitor, ubc_source_monitor
from gradwindow.content import content_fingerprint
from gradwindow.http_client import FetchedPage
from gradwindow.io import read_json, write_json
from gradwindow.programme_adapters.ubc import CATALOG_URL, UNIVERSITY_ID

URL = CATALOG_URL + "/master-of-science"
SEA = "Vancouver by the sea"
CITY = "Explore the city"


def page(banner=SEA, notice="Two references are required."):
    return f"""
    <main>
      <h1>Master of Science</h1><p>{notice}</p>
      <div class="view-gps-sits-ipo">
        <div class="views-row">September 2027 Intake
          Application Open Date 1 October 2026
          Canadian Applicant Deadline 1 March 2027
          International Applicant Deadline 1 February 2027
        </div>
        <div class="views-row">January 2028 Intake
          Application Open Date 1 April 2027
          Canadian Applicant Deadline 1 July 2027
          International Applicant Deadline 1 June 2027
        </div>
        <a href="/submit">Apply online</a>
      </div>
      <div class="view-gps-block-groups view-display-id-block_6">
        <div class="block-content--type-bottom-hero-image-full-width">{banner}</div>
      </div>
    </main>
    """


@pytest.fixture
def observe(monkeypatch, tmp_path):
    monkeypatch.setattr(
        ubc_source_monitor,
        "_PROMOTIONS",
        {hashlib.sha256(t.encode()).hexdigest() for t in (SEA, CITY)},
    )
    apps = tmp_path / "applications.json"
    state = tmp_path / "state.json"
    write_json(
        apps,
        {
            "applications": [
                {
                    "id": record_id,
                    "universityId": UNIVERSITY_ID,
                    "sourceUrl": URL,
                    "opensAt": "2026-10-01",
                    "closesAt": "2027-02-01",
                }
                for record_id in ("one", "two")
            ]
        },
    )

    def run(body, *, target=URL, truncated=False):
        requests = []

        def fetch(url, **kwargs):
            requests.append(url)
            return FetchedPage(
                body,
                body.encode(),
                target,
                200,
                "text/html",
                "utf-8",
                len(body),
                truncated,
            )

        monkeypatch.setattr(monitor, "fetch_page", fetch)
        source_monitor.monitor_application_sources(apps, state, workers=1)
        assert requests == [URL]
        entries = read_json(state)["applications"]
        assert entries["one"]["status"] == "ok"
        assert entries["one"]["changed"] == entries["two"]["changed"]
        return entries["one"]

    return run


def test_only_a_known_promotion_rotates_and_evidence_keeps_real_hash(observe, tmp_path):
    original = observe(page())
    new = observe(page(CITY))
    assert original["contentHash"] != new["contentHash"]
    assert new["contentHash"] == content_fingerprint(page(CITY))
    assert new["ubcReviewHash"] == original["ubcReviewHash"]
    assert not new["changed"] and not new["changeDetected"]
    assert not new["pendingContentHash"]
    snapshots = read_json(tmp_path / "evidence" / f"{UNIVERSITY_ID}.json")["snapshots"]
    assert snapshots["one"]["contentHash"] == new["contentHash"]


@pytest.mark.parametrize(
    ("old", "replacement"),
    [
        ("1 October 2026", "2 October 2026"),
        ("1 February 2027", "1 February 2028"),
        ("1 July 2027", "5 July 2027"),
        ("International Applicant", "Exchange Applicant"),
        ("Two references", "Three references"),
        ("Two references are required.", "No applications accepted this year."),
        ("Two references are required.", "By invitation only."),
        ("/submit", "/new-route"),
    ],
)
def test_real_change_confirmed_even_if_banner_rotates(observe, old, replacement):
    original = observe(page())
    first = observe(page(CITY).replace(old, replacement))
    assert first["changeDetected"] and not first["changed"]
    assert first["ubcReviewHash"] == original["ubcReviewHash"]
    assert first["deadlineSignalHash"] == original["deadlineSignalHash"]
    latest = page().replace(old, replacement)
    confirmed = observe(latest)
    assert confirmed["changed"] and confirmed["changeSeverity"] == "deadline"
    assert confirmed["contentHash"] == content_fingerprint(latest)
    assert confirmed["ubcReviewHash"] != original["ubcReviewHash"]
    assert not confirmed["pendingContentHash"]
    assert not observe(page(CITY).replace(old, replacement))["changeDetected"]


def test_old_hash_alone_does_not_authorize_suppression(observe, tmp_path):
    observe(page())
    path = tmp_path / "state.json"
    payload = read_json(path)
    for entry in payload["applications"].values():
        del entry["ubcReviewHash"]
    write_json(path, payload)
    assert observe(page(CITY))["changeDetected"]
    assert observe(page(CITY))["changed"]


def test_unconfirmed_exception_clears_on_reversion(observe):
    original = observe(page())
    first = observe(page(CITY, notice="A supervisor is required."))
    assert first["pendingUbcReviewHash"] != original["ubcReviewHash"]
    reverted = observe(page(CITY))
    assert not reverted["changed"]
    assert not reverted["pendingContentHash"]
    assert not reverted.get("pendingUbcReviewHash")


@pytest.mark.parametrize(
    "changes",
    [
        {"target": "https://www.grad.ubc.ca/other"},
        {"truncated": True},
    ],
)
def test_incomplete_or_redirected_responses_keep_default_checks(observe, changes):
    observe(page())
    result = observe(page(CITY), **changes)
    assert result["changeDetected"]
    assert not result.get("ubcReviewHash")


def test_unknown_banner_or_missing_calendar_never_silenced(observe):
    observe(page())
    modified = page(CITY + " Applicants must live in Canada.")
    assert observe(modified)["changeDetected"]
    assert observe(modified)["changed"]
    absent = page().replace("Application Open Date", "No intake")
    assert observe(absent)["changeDetected"]
    assert observe(absent)["changed"]


def test_intake_suspension_replacing_entire_calendar_with_rotating_promotion(observe):
    observe(page())
    body = page().replace(
        "Two references are required.",
        "Applications are not being accepted for intake into Fall 2027.",
    )
    without_table = (
        body[: body.index('<div class="view-gps-sits-ipo">')]
        + body[body.index('<div class="view-gps-block-groups') :]
    )
    assert observe(without_table)["changeDetected"]
    assert observe(without_table.replace(SEA, CITY))["changed"]


def test_scoped_to_standard_ubc_programme_urls():
    records = [{"universityId": UNIVERSITY_ID}]
    accepts = ubc_source_monitor.is_ubc_programme_source
    assert accepts(URL, records)
    assert not accepts(URL, [*records, {"universityId": "another"}])
    assert not accepts(URL + "?year=2028", records)
    assert not accepts(URL.replace("ubc.ca", "ubc.ca.example.org"), records)
