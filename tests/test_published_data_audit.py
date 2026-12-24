from __future__ import annotations

from datetime import date

import pytest

from gradwindow.published_data_audit import audit_published_data


def _window(**overrides) -> dict:
    item = {
        "id": "example-msc-fall-2027",
        "universityId": "example-university",
        "scopeType": "programme",
        "scopeId": "example-msc",
        "intake": "September 2027",
        "intakeDetails": {
            "label": "September 2027",
            "cycleYear": 2027,
            "academicYearEnd": None,
            "term": "fall",
            "startMonth": 9,
        },
        "round": "Main",
        "applicantCategories": ["all"],
        "opensAt": "2026-10-01",
        "closesAt": "2027-12-01",
        "sourceUrl": "https://example.edu/msc",
        "evidence": "Official programme deadline.",
    }
    item.update(overrides)
    return item


def test_audit_quarantines_a_deadline_far_after_the_nominal_intake() -> None:
    payload = audit_published_data([_window()], today=date(2026, 8, 26))

    assert payload["summary"]["suspiciousIntakeWindows"] == 1
    assert payload["quarantinedRecordIds"] == ["example-msc-fall-2027"]
    assert payload["issues"][0]["type"] == "suspicious-intake-window"
    assert payload["issues"][0]["nominalIntakeMonth"] == "2027-09"


def test_audit_allows_an_explicit_flexible_entry_exception() -> None:
    item = _window(evidence="Official rolling admissions with flexible entry dates.")

    payload = audit_published_data([item], today=date(2026, 8, 26))

    assert payload["issues"] == []
    assert payload["quarantinedRecordIds"] == []


def test_audit_allows_a_structured_multiple_start_entry_pattern() -> None:
    item = _window(
        entryPattern="multiple-starts",
        evidence="Official programme deadline.",
    )

    payload = audit_published_data([item], today=date(2026, 8, 26))

    assert payload["issues"] == []
    assert payload["recordTrustStatuses"] == {"example-msc-fall-2027": "current"}


def test_failed_shared_notice_is_scoped_even_during_maintenance():
    notice = "https://example.edu/opening"
    row = _window(
        closesAt="2027-02-28", evidence=f"Application opens on publication ({notice})"
    )
    fields = (
        "sourceUrl",
        "intake",
        "round",
        "applicantCategories",
        "opensAt",
        "closesAt",
    )
    failure = {"sourceUrl": notice, "affectedScope": {k: row[k] for k in fields}}
    uid = row["universityId"]
    result = audit_published_data(
        [
            row,
            {**row, "id": "second", "round": "Priority"},
            {**row, "id": "independent", "evidence": "Another official notice"},
        ],
        today=date(2026, 12, 24),
        catalog_state={
            uid: {
                "adapterDiagnostics": {"sharedOpenings": {"reviewRequired": [failure]}}
            }
        },
        adapter_health={uid: {"healthStatus": "needs-maintenance"}},
    )
    assert result["quarantinedRecordIds"] == [row["id"]]
    assert result["recordTrustStatuses"] == {
        row["id"]: "needs-review",
        "second": "current",
        "independent": "current",
    }


def test_audit_reconciles_future_published_records_to_a_healthy_snapshot() -> None:
    published = _window(closesAt="2027-09-01")
    catalog_state = {
        "example-university": {
            "windows": {},
            "lastSuccessfulAt": "2026-08-26T07:00:00+00:00",
        }
    }
    adapter_health = {
        "example-university": {
            "healthStatus": "ok",
            "lastSuccessfulAt": "2026-08-26T07:00:00+00:00",
        }
    }

    payload = audit_published_data(
        [published],
        catalog_state=catalog_state,
        adapter_health=adapter_health,
        today=date(2026, 8, 26),
    )

    assert payload["summary"]["publishedRecordsMissingFromSnapshot"] == 1
    assert payload["issues"][0]["type"] == "published-record-missing-from-snapshot"
    assert payload["issues"][0]["recommendedAction"] == "retire-or-correct-review"
    assert payload["recordTrustStatuses"][published["id"]] == "stale"


def test_audit_does_not_reconcile_against_an_unavailable_adapter() -> None:
    payload = audit_published_data(
        [_window(closesAt="2027-09-01")],
        catalog_state={"example-university": {"windows": {}}},
        adapter_health={"example-university": {"healthStatus": "needs-maintenance"}},
        today=date(2026, 8, 26),
    )

    assert payload["issues"] == []


@pytest.mark.parametrize(
    "deadline,category,expected",
    [
        ("2027-09-01", "all", "current"),
        ("2027-08-01", "all", "stale"),
        ("2027-09-01", "international", "stale"),
    ],
)
def test_deadline_only_round_cannot_refute_matching_reviewed_window(
    deadline, category, expected
):
    item = _window(closesAt="2027-09-01")
    report = audit_published_data(
        [item],
        catalog_state={
            "example-university": {
                "windows": {
                    f"example-msc::September 2027::Full-Time Program::{category}": {
                        "programmeId": "example-msc",
                        "intake": "September 2027",
                        "opensAt": None,
                        "closesAt": deadline,
                    },
                }
            }
        },
        adapter_health={"example-university": {"healthStatus": "ok"}},
        today=date(2026, 11, 19),
    )
    assert report["recordTrustStatuses"][item["id"]] == expected


@pytest.mark.parametrize(
    "key", ["detailUnvisitedProgrammeIds", "detailFailedProgrammeIds"]
)
def test_partial_detail_snapshot_cannot_retire_an_unchecked_programme(key):
    payload = audit_published_data(
        [_window(closesAt="2027-09-01")],
        catalog_state={
            "example-university": {
                "windows": {},
                "adapterDiagnostics": {key: ["example-msc"]},
            }
        },
        adapter_health={"example-university": {"healthStatus": "ok"}},
        today=date(2026, 8, 26),
    )
    assert payload["issues"] == []
    assert payload["quarantinedRecordIds"] == []


@pytest.mark.parametrize(
    ("snapshot_at", "expected"),
    [
        ("2026-10-05T07:00:00+00:00", "current"),
        ("2026-10-17T07:00:00+00:00", "stale"),
        ("2026-10-18T07:00:00+00:00", "stale"),
        (None, "stale"),
        ("invalid", "stale"),
    ],
)
def test_snapshot_must_not_predate_a_newer_official_review(snapshot_at, expected):
    item = _window(closesAt="2027-09-01", verifiedAt="2026-10-17")
    payload = audit_published_data(
        [item],
        catalog_state={
            "example-university": {"windows": {}, "lastSuccessfulAt": snapshot_at}
        },
        # Health timestamps do not establish when the catalogue was captured.
        adapter_health={
            "example-university": {
                "healthStatus": "ok",
                "lastSuccessfulAt": "2026-10-18T07:00:00+00:00",
            }
        },
        today=date(2026, 10, 18),
    )
    assert payload["recordTrustStatuses"][item["id"]] == expected


def test_audit_detects_a_changed_published_window() -> None:
    published = _window(closesAt="2027-08-01")
    identity = "example-msc::September 2027::Main::all"
    payload = audit_published_data(
        [published],
        catalog_state={
            "example-university": {
                "windows": {
                    identity: {
                        "programmeId": "example-msc",
                        "intake": "September 2027",
                        "opensAt": "2026-10-01",
                        "closesAt": "2027-07-01",
                        "sourceUrl": "https://example.edu/msc",
                        "opensAtBasis": "official",
                    }
                }
            }
        },
        adapter_health={"example-university": {"healthStatus": "ok"}},
        today=date(2026, 8, 26),
    )

    assert payload["summary"]["publishedRecordsChangedFromSnapshot"] == 1
    assert payload["issues"][0]["type"] == "published-record-changed-from-snapshot"
    assert payload["issues"][0]["differences"] == {
        "closesAt": {"published": "2027-08-01", "snapshot": "2027-07-01"}
    }
    assert payload["recordTrustStatuses"][published["id"]] == "needs-review"


def test_audit_reviews_a_source_url_only_change_without_quarantine() -> None:
    published = _window(closesAt="2027-09-01")
    identity = "example-msc::September 2027::Main::all"
    payload = audit_published_data(
        [published],
        catalog_state={
            "example-university": {
                "windows": {
                    identity: {
                        "programmeId": "example-msc",
                        "intake": "September 2027",
                        "opensAt": published["opensAt"],
                        "closesAt": published["closesAt"],
                        "sourceUrl": "https://example.edu/programmes/msc",
                        "opensAtBasis": "official",
                    }
                }
            }
        },
        adapter_health={"example-university": {"healthStatus": "ok"}},
        today=date(2026, 8, 26),
    )

    assert payload["quarantinedRecordIds"] == []
    assert payload["issues"][0]["type"] == "published-record-source-url-changed"
    assert payload["issues"][0]["severity"] == "low"
    assert payload["issues"][0]["seoDisposition"] == "allow"
    assert payload["recordTrustStatuses"][published["id"]] == "current"


def test_audit_marks_an_unreachable_record_source_without_quarantining_dates() -> None:
    item = _window(closesAt="2027-09-01")

    payload = audit_published_data(
        [item],
        source_state={item["id"]: {"status": "blocked"}},
        today=date(2026, 8, 26),
    )

    assert payload["issues"] == []
    assert payload["quarantinedRecordIds"] == []
    assert payload["recordTrustStatuses"][item["id"]] == "source-unavailable"
