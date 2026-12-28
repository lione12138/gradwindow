from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from gradwindow import masters_maintenance
from gradwindow.io import read_json
from gradwindow.masters_maintenance import (
    coverage,
    coverage_outlook,
    full_refresh_status,
    group_reviews,
    render_summary,
    review_batches,
)

TODAY = date(2026, 12, 23)


def test_active_schedules_only_watch_opted_in_and_still_submittable(monkeypatch):
    proof = {"evidence": [{"watchExcerpt": True}]}
    proofs = {"active": proof, "expired": proof, "other": {"evidence": [{}]}}
    monkeypatch.setattr(masters_maintenance, "load_checks", lambda: proofs)
    rows = [
        window("active", TODAY.isoformat()),
        window("expired", TODAY.isoformat(), "before"),
        window("other"),
        window("unknown"),
    ]
    assert list(masters_maintenance._active_schedules(rows, TODAY)) == [
        (rows[0], proof)
    ]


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


def test_batch_versions_only_for_the_same_page_and_all_the_same_windows():
    records = [window("a"), window("b")]
    items = [
        change("a"),
        change("b"),
        {**change("a", "abc012abc013"), "status": "investigating"},
        change("b", "abc012abc013"),
        change("a", "abc012abc014"),
        change("a", "abc012abc015", "https://school.edu/other"),
    ]
    groups = group_reviews(items, records, TODAY)
    batches = review_batches(groups, records)
    assert len(groups) == 4
    assert [b["groupIndexes"] for b in batches] == [[0, 1], [2], [3]]
    assert batches[0]["reviewCount"] == 4
    assert batches[0]["investigating"] == 1
    assert batches[0]["priority"] == "urgent"
    assert batches[0]["lastSubmissionDay"] == "2026-12-25"
    assert batches == review_batches(
        group_reviews(items[::-1], records, TODAY), records
    )


def test_version_batches_never_hide_unmapped_mixed_or_non_window_changes():
    records = [window("a")]
    items = [
        change("a"),
        change("a", "abc012abc014"),
        change("missing", "abc012abc015"),
        change("missing", "abc012abc016"),
        {**change("a", "abc012abc017"), "universityId": "other"},
        {**change("a", "abc012abc018"), "universityId": "other"},
        {
            **change("a"),
            "type": "content-change",
            "id": "content-change:one:abc012abc014",
        },
        {**change("a"), "type": "window-source-error", "id": "window-source-error:a"},
        change("a", "unknown"),
    ]
    groups = group_reviews(items, records, TODAY)
    batches = review_batches(groups, records)
    assert len(groups) == len(batches) == 8
    assert sum(b["reviewCount"] for b in batches) == len(items)
    assert [b["groupIndexes"] for b in batches] == [[i] for i in range(len(groups))]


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


def test_last_official_date_uses_latest_trusted_round_per_school():
    records = [
        window("late", "2027-01-23", "before"),
        window("early", "2026-12-28"),
        window("untrusted", "2027-06-30"),
        window("closed", "2026-12-23", "before", school="two"),
        window("final", "2026-12-23", school="three"),
        window("beyond", "2027-01-23", school="four"),
        window("other", school="not-in-ranking"),
    ]
    deadlines = [
        {"universityId": "one", "closesAt": "2027-01-01"},
        {
            "universityId": "two",
            "closesAt": "2026-12-30",
            "deadlineSemantics": "before",
        },
        {"universityId": "five", "closesAt": "2026-12-22"},
        {"universityId": "six", "closesAt": "2027-01-25"},
    ]
    stats = coverage(
        {"one", "two", "three", "four", "five", "six"},
        {},
        records,
        {"untrusted": "stale"},
        deadlines,
        TODAY,
    )
    assert stats["schoolsWithBoth"] == 1
    assert stats["schoolsWithWindowsOnly"] == 2
    assert stats["schoolsWithDeadlinesOnly"] == 2
    assert stats["schoolsWithoutDates"] == ["five"]
    assert stats["schoolsWithAnyDate"] == 5
    assert stats["fullWindowsExpiringWithin30Days"] == [
        {"universityId": "three", "lastSubmissionDay": "2026-12-23"},
        {"universityId": "one", "lastSubmissionDay": "2027-01-22"},
    ]
    assert stats["expiringWithin30Days"] == [
        {"universityId": "three", "lastSubmissionDay": "2026-12-23"},
        {"universityId": "two", "lastSubmissionDay": "2026-12-29"},
        {"universityId": "one", "lastSubmissionDay": "2027-01-22"},
    ]


def test_opening_priorities_require_a_later_date_that_survives_the_horizon():
    schools = {"due", "gap", "covered", "too-soon", "unknown"}
    windows = [
        window("short", "2026-12-24", school="due"),
        window("other", "2026-12-25", school="due"),
        window("at-horizon", "2027-01-22", school="covered"),
        window("excluded", "2027-04-30", school="gap"),
    ]
    deadlines = [
        {"universityId": "gap", "closesAt": "2027-01-22"},
        {"universityId": "due", "closesAt": "2027-02-01"},
        {"universityId": "due", "closesAt": "2026-12-27"},
        {"universityId": "due", "closesAt": "2027-02-03"},
        {"universityId": "covered", "closesAt": "2027-02-01"},
        {"universityId": "other-ranking", "closesAt": "2027-02-01"},
        {
            "universityId": "too-soon",
            "closesAt": "2027-01-22",
            "deadlineSemantics": "before",
        },
    ]
    stats = coverage(schools, {}, windows, {"excluded": "stale"}, deadlines, TODAY)
    assert stats["openingReviewPriorities"] == [
        {
            "universityId": "due",
            "lastFullSubmissionDay": "2026-12-25",
            "deadlinesAtHorizon": 2,
            "lastSubmissionDay": "2027-02-03",
        },
        {
            "universityId": "gap",
            "lastFullSubmissionDay": None,
            "deadlinesAtHorizon": 1,
            "lastSubmissionDay": "2027-01-22",
        },
    ]


def test_source_worklist_groups_surviving_records_only_for_expiring_schools():
    stats = {
        "openingReviewPriorities": [
            dict(universityId="due", lastFullSubmissionDay="2026-12-25"),
            dict(universityId="gap", lastFullSubmissionDay=None),
        ]
    }
    row = dict(
        id="b",
        universityId="due",
        closesAt="2027-01-22",
        sourceUrl="https://example.edu",
    )
    records = [
        row,
        row,
        row | dict(id="a"),
        row | dict(id="before", deadlineSemantics="before"),
        row | dict(id="other", universityId="gap"),
        row | dict(id="stable", universityId="covered"),
    ]
    assert masters_maintenance.opening_sources(
        stats, records, TODAY, expiring=True
    ) == [dict(universityId="due", sourceUrl=row["sourceUrl"], deadlineIds=["a", "b"])]
    assert masters_maintenance.opening_sources(
        stats, records, TODAY, expiring=False
    ) == [dict(universityId="gap", sourceUrl=row["sourceUrl"], deadlineIds=["other"])]


def test_expiries_warn_when_current_target_will_lapse_even_if_30_day_floor_holds():
    stats = {
        "schools": 200,
        "schoolsWithUsableWindows": 181,
        "fullWindowsExpiringWithin30Days": [
            {"lastSubmissionDay": day}
            for day in ("2027-01-04", "2027-01-07", "2027-01-07")
        ],
    }
    today = date(2026, 12, 28)
    full = coverage_outlook(stats, today, full_windows=True)
    assert full["currentTargetSchools"] == 180
    assert full["additionalSchoolsNeededNow"] == 0
    assert full["minimumDurableAdditions"] == 0
    assert full["firstDayBelowCurrentTarget"] == "2027-01-08"
    assert full["firstDayBelowTarget"] is None
    assert full["schoolsAfter30Days"] == 178


@pytest.mark.parametrize(("losses", "needed"), [(7, 3), (10, 3), (12, 5)])
def test_long_lived_periods_close_both_coverage_gaps(losses, needed):
    stats = {
        "schools": 200,
        "schoolsWithUsableWindows": 177,
        "fullWindowsExpiringWithin30Days": [
            {"lastSubmissionDay": "2027-01-07"} for _ in range(losses)
        ],
    }
    full = coverage_outlook(stats, date(2026, 12, 28), full_windows=True)
    assert full["additionalSchoolsNeededNow"] == 3
    assert full["additionalSchoolsNeeded"] == max(0, losses - 7)
    assert full["minimumDurableAdditions"] == needed


def test_later_deadline_only_route_does_not_extend_full_window_coverage():
    schools = {str(i) for i in range(200)}
    windows = [
        window(str(i), "2027-04-05" if i > 1 else "2026-12-30", school=str(i))
        for i in range(171)
    ]
    windows += [window("earlier", "2026-12-28", school="0")]
    deadlines = [{"universityId": str(i), "closesAt": "2027-06-30"} for i in range(185)]
    stats = coverage(schools, {}, windows, {}, deadlines, TODAY)
    assert coverage_outlook(stats, TODAY)["schoolsAfter30Days"] == 185
    full = coverage_outlook(stats, TODAY, full_windows=True)
    assert full["targetSchools"] == 170
    assert full["firstDayBelowCurrentTarget"] == TODAY.isoformat()
    assert full["firstDayBelowTarget"] == "2026-12-31"
    assert full["schoolsAfter30Days"] == 169
    assert full["additionalSchoolsNeeded"] == 1
    assert full["losses"] == [
        {"date": "2026-12-31", "schoolsLost": 2, "remaining": 169}
    ]


def test_coverage_outlook_tracks_distinct_school_losses_after_last_day():
    stats = {
        "schools": 200,
        "schoolsWithAnyDate": 194,
        "expiringWithin30Days": [
            {"universityId": f"school-{i}", "lastSubmissionDay": day}
            for i, day in enumerate(
                ["2027-01-04"] * 4 + ["2027-01-08"] * 2 + ["2027-01-26"]
            )
        ],
    }
    outlook = coverage_outlook(stats, date(2026, 12, 27))
    assert outlook["targetSchools"] == 190
    assert outlook["firstDayBelowTarget"] == "2027-01-09"
    # January 26 is still a valid submission day at the end of the horizon.
    assert outlook["schoolsAfter30Days"] == 188
    assert outlook["additionalSchoolsNeeded"] == 2
    assert outlook["losses"] == [
        {"date": "2027-01-05", "schoolsLost": 4, "remaining": 190},
        {"date": "2027-01-09", "schoolsLost": 2, "remaining": 188},
    ]
    assert (
        coverage_outlook(stats | {"schoolsWithAnyDate": 197}, TODAY)[
            "firstDayBelowTarget"
        ]
        is None
    )


def test_coverage_outlook_counts_only_last_usable_day_in_ranking():
    stats = coverage(
        {"one", "two", "three"},
        {},
        [
            window("duplicate", "2026-12-24"),
            window("future", "2027-02-05"),
            window("untrusted", "2027-03-01", school="two"),
        ],
        {"untrusted": "stale"},
        [
            {
                "universityId": "two",
                "closesAt": "2026-12-24",
                "deadlineSemantics": "before",
            }
        ],
        TODAY,
    )
    outlook = coverage_outlook(stats, TODAY)
    assert outlook["targetSchools"] == 3
    assert outlook["firstDayBelowTarget"] == TODAY.isoformat()
    assert outlook["schoolsAfter30Days"] == 1
    assert outlook["losses"] == [
        {"date": "2026-12-24", "schoolsLost": 1, "remaining": 1}
    ]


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
            "universities": [
                {"id": "one"},
                {"id": "two", "undergraduateOnly": True, "qsPosition": 1},
                {"id": "in", "qsRank": 199, "qsPosition": 200},
                {"id": "out", "qsRank": 199, "qsPosition": 201},
                {"id": "unranked", "qsPosition": None},
            ]
        },
        "programme-adapter-health.json": {"universities": {}},
        "applications.json": {"applications": []},
        "programme-catalog-state.json": {
            "universities": {"one": {"programmes": {"current": {}}}}
        },
        "application-source-state.json": {"applications": {}},
        "review-queue.json": {"items": [change("missing")]},
        "refresh-status.json": {},
        "masters-renewal.json": {
            "asOf": "2026-12-20",
            "scheduleChecks": {
                "due": 4,
                "renewed": 3,
                "needsReview": 1,
                "details": [{"reason": "unsafe text"}],
            },
            "deadlineFollowUps": {
                "due": 4,
                "checked": 3,
                "deferred": 1,
                "unavailable": 1,
                "needsReview": 2,
                "sources": [{"sourceUrl": "unsafe text"}],
            },
        },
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
    assert report["coverage"]["schools"] == 4
    assert report["qsTop200Coverage"]["schools"] == 1
    assert report["qsTop200Coverage"]["schoolsWithoutDates"] == ["in"]
    assert "QS top 200 · **0/1**" in render_summary(report)
    assert report["qsTop200Coverage"]["outlook"]["additionalSchoolsNeeded"] == 1
    full = report["qsTop200Coverage"]["fullWindowOutlook"]
    assert full["additionalSchoolsNeeded"] == 1
    assert full["firstDayBelowTarget"] == report["asOf"]
    assert "85% target" in render_summary(report)
    assert "90% target" in render_summary(report)
    assert "openingReviewPriorities" in render_summary(report)
    assert f"Full periods below target from {report['asOf']}" in render_summary(report)
    assert "95% target" in render_summary(report)
    assert report["renewal"]["asOf"] == "2026-12-20"
    assert report["renewal"]["scheduleChecks"]["renewed"] == 3
    assert report["renewal"]["deadlineFollowUps"]["needsReview"] == 2
    summary = render_summary(report)
    assert "Last renewal run · 2026-12-20 UTC" in summary
    assert "3 renewed" in summary and "1 awaiting review" in summary
    assert "2 awaiting review" in summary and "1 unavailable" in summary
    assert "data/ops/reports/masters-renewal.json" in summary
    assert "unsafe text" not in summary
    assert report["deadlineReview"][0]["draft"]["programmeId"] == "p"
    assert len(report["deadlineReview"]) == 1
    assert report["blockedIntakes"][0]["draft"]["programmeId"] == "old"
    assert report["guidanceDue"] == [{"reviewThrough": "2026-01-01"}]
    assert report["reviewGroups"][0]["priority"] == "unresolved"
    assert report["reviewBatches"][0]["groupIndexes"] == [0]
    assert "reviewBatches" in render_summary(report)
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
    publication = workflow.split("add-paths: |", 1)[1].split("\n\n", 1)[0]
    assert "data/ops/" in publication.split()
