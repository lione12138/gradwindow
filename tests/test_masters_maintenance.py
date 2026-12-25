from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from gradwindow import masters_maintenance
from gradwindow.io import read_json
from gradwindow.masters_maintenance import (
    coverage,
    full_refresh_status,
    group_reviews,
    render_summary,
)

TODAY = date(2026, 12, 23)


def window(key, day="2026-12-25", semantics="on", school="one"):
    return {
        "id": key,
        "universityId": school,
        "opensAt": "2026-11-01",
        "closesAt": day,
        "deadlineSemantics": semantics,
    }


def change(record, version="abc012abc012", url="https://school.edu/apply"):
    return {
        "id": f"window-source-change:{record}:{version}",
        "type": "window-source-change",
        "recordId": record,
        "universityId": "one",
        "url": url,
        "status": "pending",
        "detectedAt": "2026-12-18T12:00:00+00:00",
    }


def test_review_groups_deduplicate_source_versions_and_preserve_ids():
    items = [
        change("a"),
        {**change("b"), "status": "investigating"},
        change("c", "abc012abc013"),
        change("d", url="https://school.edu/other"),
        {**change("e"), "status": "resolved"},
        change("f", ""),
        change("g", ""),
    ]
    records = [window("a"), window("b", "2026-12-24", "before")]
    groups = group_reviews(items, records, TODAY)
    assert len(groups) == 5
    assert groups[0]["lastSubmissionDay"] == "2026-12-23"
    assert groups[0]["recordIds"] == ["a", "b"]
    assert groups[0]["unexpiredRecords"] == 2
    assert groups[0]["reviewIds"] == sorted(i["id"] for i in items[:2])
    assert groups[0]["investigating"] == 1
    assert groups == group_reviews(items[::-1], records, TODAY)


def test_review_errors_and_old_or_missing_records_do_not_hide_urgent_work():
    alert = {
        **change("x"),
        "id": "window-source-error:x",
        "type": "window-source-error",
        "reason": "HTTP 403",
    }
    items = [
        change("old", "abc012abc001"),
        alert,
        change("x"),
        change("missing", "abc012abc002"),
    ]
    records = [window("old", "2026-12-23", "before"), window("x")]
    groups = group_reviews(items, records, TODAY)
    assert len(groups) == 4
    assert [g["recordIds"] for g in groups[:2]] == [["x"], ["x"]]
    assert groups[-1]["recordIds"] == ["old"]
    assert groups[-1]["lastSubmissionDay"] is None


def test_health_does_not_imply_usable_dates_and_deadlines_are_separate():
    records = [
        window("open"),
        window("closed", "2026-12-23", "before"),
        window("review", school="two"),
        {**window("future", school="four"), "opensAt": "2026-12-24"},
    ]
    deadlines = [
        {"universityId": "three", "closesAt": "2026-12-25"},
        {
            "universityId": "three",
            "closesAt": "2026-12-23",
            "deadlineSemantics": "before",
        },
    ]
    health = {
        "one": {"healthStatus": "ok"},
        "two": {"healthStatus": "ok"},
        "three": {"healthStatus": "error"},
    }
    stats = coverage(
        {"one", "two", "three", "four"},
        health,
        records,
        {"review": "needs-review"},
        deadlines,
        TODAY,
    )
    assert stats["healthyAdapters"] == 2
    assert stats["healthyWithoutCurrentWindows"] == ["two"]
    assert stats["usableWindows"] == 2
    assert stats["schoolsWithUsableWindows"] == 2
    assert stats["openWindows"] == 1
    assert stats["excludedWindows"] == {"needs-review": 1}
    assert stats["reviewedDeadlines"] == 1
    assert stats["schoolsWithAnyDate"] == 3
    assert stats["schoolsWithoutDates"] == ["two"]
    summary = render_summary(
        {
            "asOf": TODAY.isoformat(),
            "coverage": stats,
            "fullRefresh": {"lastRun": None, "status": "missing"},
            "reviewItems": 1,
            "reviewGroups": group_reviews([change("open")], records, TODAY),
        }
    )
    assert "Healthy adapters | 2" in summary
    assert "Unexpired trusted official windows | 2 | 2" in summary
    assert "Open official windows | 1 | 1" in summary
    assert "Unexpired reviewed deadlines only | 1 | 1" in summary
    assert "2026-12-25 · one · abc012abc012" in summary
    assert "https://school.edu" not in summary


@pytest.mark.parametrize(
    ("last_run", "expected"),
    [
        (None, "missing"),
        ("bad timestamp", "invalid"),
        ("2026-12-23T16:00:00Z", "invalid"),
        ("2026-12-21T07:00:00+08:00", "stale"),
        ("2026-12-22T00:00:00Z", "current"),
    ],
)
def test_refresh_alert_uses_full_run_even_if_source_check_is_recent(last_run, expected):
    now = datetime(2026, 12, 23, tzinfo=timezone.utc)
    data = {"lastSuccessfulMonitoringRun": last_run, "pageCheckedAt": now.isoformat()}
    assert full_refresh_status(data, now)["status"] == expected


def test_read_only_snapshot_reports_missing_full_run(tmp_path, monkeypatch, capsys):
    inputs = {
        "universities.json": {
            "universities": [{"id": "one"}, {"id": "two", "undergraduateOnly": True}]
        },
        "programme-adapter-health.json": {"universities": {}},
        "applications.json": {"applications": []},
        "programme-catalog-state.json": {
            "universities": {"one": {"programmes": {"current": {}}}}
        },
        "application-source-state.json": {"applications": {}},
        "review-queue.json": {"items": [change("missing")]},
        "refresh-status.json": {},
        "programme-guidance.json": {"policies": [{"reviewThrough": "2026-01-01"}]},
    }
    monkeypatch.setattr(
        masters_maintenance, "read_json", lambda path, *args: inputs[path.name]
    )
    monkeypatch.setattr(
        masters_maintenance, "load_reviewed_deadlines", lambda: {"deadlines": []}
    )
    monkeypatch.setattr("sys.argv", ["masters_maintenance", "--output", str(tmp_path)])

    def review_queue(*, evidence_audit, **kw):
        evidence_audit.extend(
            [
                {"universityId": "one", "programmeId": pid, "status": status}
                for pid, status in [
                    ("missing", "missing-evidence"),
                    ("current", "missing-evidence"),
                    ("current", "relative-year"),
                    ("current", "relative-year"),
                ]
            ]
        )
        return [
            {"draft": {"programmeId": "p"}},
            {
                "draft": {"programmeId": "old"},
                "reviewBlocker": "Missing intake cycle year",
            },
        ]

    monkeypatch.setattr(masters_maintenance, "review_queue", review_queue)
    masters_maintenance.main()
    assert "::warning" in capsys.readouterr().out
    report = read_json(tmp_path / "maintenance.json")
    assert report["coverage"]["schools"] == 1
    assert report["deadlineReview"][0]["draft"]["programmeId"] == "p"
    assert len(report["deadlineReview"]) == 1
    assert report["blockedIntakes"][0]["draft"]["programmeId"] == "old"
    assert report["guidanceDue"] == [{"reviewThrough": "2026-01-01"}]
    assert report["reviewGroups"][0]["priority"] == "unresolved"
    evidence = report["deadlineEvidence"]
    assert evidence["observations"][0]["status"] == "not-in-catalogue"
    assert evidence["byUniversity"] == {
        "one": {"not-in-catalogue": 1, "missing-evidence": 1, "relative-year": 2}
    }
    assert (
        "one · missing-evidence 1, not-in-catalogue 1, relative-year 2"
        in render_summary(report)
    )
    assert (tmp_path / "summary.md").read_text(encoding="utf-8") == render_summary(
        report
    )


def test_workflow_measures_checked_in_state_before_pipeline_and_publication():
    workflow = Path(".github/workflows/update-data.yml").read_text(encoding="utf-8")
    assert workflow.index("python -m gradwindow.masters_maintenance") < workflow.index(
        "- name: Run daily pipeline"
    )
    assert "steps.masters_review.outcome == 'success'" in workflow
    assert "github.event_name != 'push' && '--check-notices'" in workflow
    assert "path: ${{ runner.temp }}/masters-maintenance/" in workflow
    assert "Test refreshed data before publication" in workflow
