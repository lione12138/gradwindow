import json
import sys
from datetime import date, timedelta

import pytest

from gradwindow import cli, deadline_followups, masters_maintenance, masters_renewal
from gradwindow.http_client import DEFAULT_USER_AGENT, FetchedPage
from gradwindow.io import read_json, write_json

TODAY = date(2027, 1, 1)
TEXT = "Fall 2027 deadline: January 2, 2027"
SCHEDULES = {
    "due": 2,
    "renewed": 1,
    "needsReview": 1,
    "details": [{"reason": "unchanged"}, {"reason": "new-cycle"}],
}


def deadline(key, school="one"):
    url = f"https://example.edu/{key}"
    return {
        "id": key,
        "universityId": school,
        "programmeId": key,
        "intake": "Fall 2027",
        "round": "Final",
        "applicantCategories": ["all"],
        "verifiedAt": "2026-12-27",
        "closesAt": "2027-01-02",
        "sourceUrl": url,
        "evidence": [{"sourceUrl": url, "excerpt": TEXT}],
    }


@pytest.fixture
def data(tmp_path, monkeypatch):
    directory = {
        "universities": [
            {
                "id": uid,
                "officialDomains": ["example.edu"],
                "undergraduateOnly": uid == "ug",
            }
            for uid in ("one", "two", "ug")
        ]
    }
    path = tmp_path / "universities.json"
    write_json(path, directory)
    monkeypatch.setattr(deadline_followups, "UNIVERSITIES_PATH", path)
    monkeypatch.setattr(
        masters_renewal, "MASTERS_RENEWAL_PATH", tmp_path / "masters-renewal.json"
    )
    applications = []
    deadlines = []
    inputs = {
        path.name: directory,
        "programme-adapter-health.json": {"universities": {}},
        "applications.json": {"applications": applications},
        "programme-catalog-state.json": {"universities": {}},
        "application-source-state.json": {"applications": {}},
    }
    monkeypatch.setattr(masters_maintenance, "read_json", lambda p: inputs[p.name])
    monkeypatch.setattr(
        masters_maintenance, "load_reviewed_deadlines", lambda: {"deadlines": deadlines}
    )
    calls = []

    def schedule(today, previous):
        assert previous is None or previous == SCHEDULES
        calls.append(("schedule", today))
        return SCHEDULES

    def audit(rows, *, today, **kwargs):
        assert calls[-1] == ("schedule", today)
        assert rows is applications
        return {"recordTrustStatuses": {"stale-window": "stale"}}

    monkeypatch.setattr(masters_renewal, "run_schedule_checks", schedule)
    monkeypatch.setattr(masters_maintenance, "audit_published_data", audit)
    return deadlines, applications


def test_renewal_retains_expired_watch_and_routes_new_cycle_to_review(
    data, monkeypatch
):
    deadlines, applications = data
    deadlines.extend(
        [
            deadline("tracked"),
            deadline("covered"),
            deadline("later", "two"),
            deadline("ug", "ug"),
        ]
    )
    for key, school, day in [
        ("stale-window", "one", "2027-08-01"),
        ("covered", "one", "2027-01-02"),
        ("future", "two", "2027-08-01"),
    ]:
        applications.append(
            {
                **deadline(key, school),
                "opensAt": "2026-11-01",
                "closesAt": day,
                "scopeType": "programme",
                "scopeId": key,
            }
        )
    fetched = []

    def fetch(url, *, user_agent, timeout, attempts):
        fetched.append((url, user_agent, timeout, attempts))
        body = TEXT if len(fetched) == 1 else TEXT + ". Fall 2028 admissions"
        return FetchedPage(body, b"", url, 200, "text/html", "utf-8", len(body), False)

    monkeypatch.setattr(masters_renewal, "fetch_page", fetch)
    first = masters_renewal.run_renewal(TODAY)
    assert read_json(masters_renewal.MASTERS_RENEWAL_PATH) == first
    assert first["scheduleChecks"] == SCHEDULES
    sources = first["deadlineFollowUps"]["sources"]
    assert [s["deadlineIds"] for s in sources] == [["tracked"]]
    assert sources[0]["status"] == "matched"
    assert fetched == [(deadlines[0]["sourceUrl"], DEFAULT_USER_AGENT, 15, 1)]
    second = masters_renewal.run_renewal(TODAY + timedelta(days=1))
    assert second["deadlineFollowUps"]["checked"] == 0
    third = masters_renewal.run_renewal(TODAY + timedelta(days=7))
    followups = third["deadlineFollowUps"]
    assert followups["checked"] == followups["needsReview"] == 1
    assert followups["sources"][0]["reason"] == "new-cycle"
    assert followups["sources"][0]["baselineHash"] == sources[0]["baselineHash"]
    assert deadlines[0] == deadline("tracked")
    assert len(fetched) == 2


def test_deadline_page_budget_and_standalone_summary(data, monkeypatch, capsys):
    deadlines, _ = data
    deadlines.extend(deadline(str(i)) for i in range(26))
    fetched = []

    def fail(url, **kwargs):
        fetched.append(url)
        raise TimeoutError

    monkeypatch.setattr(masters_renewal, "fetch_page", fail)
    run = masters_renewal.run_renewal
    monkeypatch.setattr(masters_renewal, "run_renewal", lambda: run(TODAY))
    monkeypatch.setattr(sys, "argv", ["masters_renewal"])
    masters_renewal.main()
    summary = json.loads(capsys.readouterr().out)
    assert summary["asOf"] == TODAY.isoformat()
    assert "details" not in summary["scheduleChecks"]
    assert summary["deadlineFollowUps"] == {
        "due": 26,
        "checked": 24,
        "deferred": 2,
        "unavailable": 24,
        "needsReview": 0,
    }
    assert len(set(fetched)) == len(fetched) == 24
    saved = read_json(masters_renewal.MASTERS_RENEWAL_PATH)
    assert len(saved["deadlineFollowUps"]["sources"]) == 26


@pytest.mark.parametrize("skip", [False, True])
def test_pipeline_renews_after_monitor_before_final_predictions(monkeypatch, skip):
    calls = []
    args = ["gradwindow", "pipeline", "--skip-build"]
    monkeypatch.setattr(sys, "argv", args + (["--skip-monitor"] if skip else []))

    def step(name, result=None):
        def run(*args, **kwargs):
            calls.append(name)
            return result

        monkeypatch.setattr(cli, name, run)

    step("generate_predictions")
    step("generate_recurring_windows")
    step("_validate_or_exit")
    step("monitor_universities", {})
    step("monitor_application_sources", {})
    step("_run_dedicated_discovery", ([], set()))
    step("update_adapter_health", {"meta": {"summary": {}}})
    step("run_generic_discovery_batch", {"summary": {}})
    step("_auto_approve_programmes")
    step("approve_official_adapter_window_candidates")
    step("update_deadlines", {"results": []})
    union = {
        "policiesVerified": 0,
        "targetUniversities": 0,
        "universitiesWithWindows": 0,
    }
    step("generate_coverage", {"rankingCoverage": {"union": union}})
    step("generate_readmes")
    step("generate_published_data_audit", {"summary": {}})
    step("generate_review_outputs", ("review", {"pendingReview": 0}))
    step("generate_refresh_status", {"lastSuccessfulMonitoringRun": "now"})

    def renew():
        calls.append("renew")
        return {}

    monkeypatch.setattr(masters_renewal, "run_renewal", renew)
    cli.main()
    if skip:
        assert "renew" not in calls
        assert "monitor_application_sources" not in calls
    else:
        assert calls.count("renew") == 1
        assert calls.index("monitor_application_sources") < calls.index("renew")
        assert calls[calls.index("renew") + 1] == "generate_predictions"
