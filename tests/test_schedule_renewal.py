from __future__ import annotations

import hashlib
from copy import deepcopy
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from gradwindow import published_data_audit, verified_sources
from gradwindow import schedule_renewal as renewal
from gradwindow.io import read_json, write_json
from gradwindow.source_monitor import _rechecks, _select_urls
from gradwindow.window_reviews import observation_fingerprint

TODAY = date(2027, 1, 17)
CHECKED = "2027-01-17T12:00:00Z"
ORIGINAL = "2026-12-27T01:00:00Z"
URL = "https://apply.example.edu/msc"
QUOTE = "Fall 2027: apply from 15 October 2026 to 20 March 2027."
DIGEST = "c" * 64


def _excerpt(text):
    return {"excerpt": text, "excerptHash": hashlib.sha256(text.encode()).hexdigest()}


@pytest.fixture
def case(tmp_path, monkeypatch):
    row = dict(
        id="one",
        universityId="school",
        scopeType="programme",
        scopeId="msc",
        sourceUrl=URL,
        applicationUrl=URL,
        opensAt="2026-10-15",
        closesAt="2027-03-20",
        applicantCategories=["all"],
        round="Main",
        intake="Fall 2027",
        verifiedAt="2026-12-27",
    )
    proof = dict(
        method="reviewed-schedule",
        universityId="school",
        programmeId="msc",
        title="MSc",
        sourceUrl=URL,
        reason="Official schedule verified",
        observations={"one": observation_fingerprint(row)},
        evidence=[dict(sourceUrl=URL, excerpt=QUOTE)],
        monitorHash=DIGEST,
        checkedAt=ORIGINAL,
        reviewedBy="original reviewer",
    )
    decision = dict(
        status="approved",
        universityId="school",
        sourceUrl=URL,
        reviewedBy="reviewer",
        reviewedAt=ORIGINAL,
        openingBasis="official",
        record=deepcopy(row),
    )
    monitor = dict(
        recordId="one",
        universityId="school",
        url=URL,
        contentHash=DIGEST,
        status="ok",
        httpStatus=200,
        runStatus="checked",
        checkedAt=CHECKED,
        lastSuccessfulAt=CHECKED,
        truncated=False,
        fingerprintVersion=renewal.FINGERPRINT_VERSION,
    )
    snapshot = dict(
        recordId="one",
        universityId="school",
        sourceUrl=URL,
        finalUrl=URL,
        capturedAt=CHECKED,
        contentHash=DIGEST,
        truncated=False,
        **_excerpt(QUOTE),
    )
    state = dict(
        programmes={"msc": dict(name="MSc", parseStatus="catalogue-only")},
        windowStatus="monitoring",
        windows={},
        lastSuccessfulAt=CHECKED,
    )
    schools = dict(universities=[dict(id="school", officialDomains=["example.edu"])])
    files = {
        renewal.APPLICATIONS_PATH: {"applications": [row]},
        renewal.WINDOW_CANDIDATES_PATH: {"items": [decision]},
        renewal.PROGRAMME_CANDIDATES_PATH: {"items": []},
        renewal.REVIEW_QUEUE_PATH: {"items": []},
        renewal.APPLICATION_SOURCE_STATE_PATH: {"applications": {"one": monitor}},
        renewal.PROGRAMME_CATALOG_STATE_PATH: {"universities": {"school": state}},
        renewal.PROGRAMME_ADAPTER_HEALTH_PATH: {
            "universities": {"school": {"healthStatus": "ok"}}
        },
    }
    snapshots = {"one": snapshot}
    reviews = {}
    monkeypatch.setattr(renewal, "PATH", tmp_path / "checks.json")
    monkeypatch.setattr(
        verified_sources, "UNIVERSITIES_PATH", tmp_path / "schools.json"
    )
    write_json(verified_sources.UNIVERSITIES_PATH, schools)
    monkeypatch.setattr(published_data_audit, "window_reviews", lambda _: reviews)
    monkeypatch.setattr(
        renewal, "read_evidence_snapshot", lambda d, uid, key: snapshots.get(key)
    )
    monkeypatch.setattr(
        renewal,
        "read_json",
        lambda path: read_json(path) if path == renewal.PATH else files[path],
    )

    def run():
        write_json(renewal.PATH, {"checks": [proof]})
        prior = deepcopy(files)
        report = renewal.run_schedule_checks(TODAY)
        assert files == prior
        updated = read_json(renewal.PATH)["checks"][0]
        if not report["renewed"]:
            assert updated == proof
        return report, updated

    return SimpleNamespace(
        run=run,
        row=row,
        proof=proof,
        decision=decision,
        monitor=monitor,
        snapshot=snapshot,
        snapshots=snapshots,
        state=state,
        files=files,
        reviews=reviews,
    )


@pytest.mark.parametrize(
    "fields",
    [
        {"status": "error"},
        {"status": "blocked"},
        {"status": "http-error"},
        {"pendingContentHash": "b" * 64},
    ],
)
def test_interrupted_active_sources_use_bounded_retry_slots(case, fields):
    yesterday = "2027-01-16T12:00:00Z"
    item = dict(case.monitor, checkedAt=yesterday, lastSuccessfulAt=yesterday)
    item.update(fields)
    original = item.copy()
    expired = dict(case.row, closesAt="2027-01-16")
    rows = [expired, case.row, dict(case.row, id="two")]
    watches = _rechecks({}, rows, {URL: item}, today=TODAY)
    assert watches == [{"url": URL, "recheckOn": "2027-01-17"}]
    assert item == original
    assert _select_urls(["a", "b", "c", "d", URL], 4, watches, "2027-01-17") == {
        "a",
        "b",
        "c",
        URL,
    }
    assert not _rechecks({}, [expired], {URL: item}, today=TODAY)
    for updates in [
        dict(checkedAt=CHECKED),
        dict(lastSuccessfulAt=ORIGINAL),
        dict(contentHash=None),
        dict(checkedAt="bad"),
        dict(status="ok", pendingContentHash=None),
    ]:
        assert not _rechecks({}, rows, {URL: item | updates}, today=TODAY)


@pytest.mark.parametrize("reason", ["page-changed", "new-cycle"])
def test_changed_or_new_cycle_cannot_auto_clear_when_original_returns(case, reason):
    if reason == "page-changed":
        case.proof["checkedAt"] = "2027-01-15T12:00:00Z"
        case.monitor["changeDetected"] = True
    else:
        case.snapshot.update(_excerpt(QUOTE + " Applications for Fall 2028."))
    report, _ = case.run()
    assert report["details"][0]["reason"] == reason
    case.monitor["changeDetected"] = False
    case.snapshot.update(_excerpt(QUOTE))
    second = renewal.run_schedule_checks(TODAY, report)
    assert second == report
    assert read_json(renewal.PATH)["checks"] == [case.proof]


def test_first_renewal_keeps_reviewer_and_original_timestamp(case):
    report, proof = case.run()
    assert report["renewed"] == report["due"] == 1
    assert report["needsReview"] == 0
    assert proof == case.proof | dict(checkedAt=CHECKED, reviewedAt=ORIGINAL)
    case.proof["reviewedAt"] = "2026-11-27T12:00:00Z"
    assert case.run()[1] == case.proof | dict(checkedAt=CHECKED)


@pytest.mark.parametrize(
    ("age", "due", "renewed"), [(20, 0, 0), (21, 1, 1), (29, 1, 1), (30, 1, 0)]
)
def test_only_renew_during_last_nine_valid_days(case, age, due, renewed):
    case.proof["checkedAt"] = f"{TODAY - timedelta(days=age)}T01:00:00Z"
    report, _ = case.run()
    assert (report["due"], report["renewed"]) == (due, renewed)


@pytest.mark.parametrize(
    "change",
    [
        dict(runStatus="deferred"),
        dict(lastSuccessfulAt=ORIGINAL),
        dict(url=URL + "/redirect"),
        dict(requestedUrl=URL + "/different"),
        dict(httpStatus=206),
        dict(truncated=True),
        dict(status="blocked"),
        dict(changeDetected=True),
        dict(changed=True),
        dict(contentHash="d" * 64),
        dict(pendingContentHash="d" * 64),
        dict(pendingChangeCount=1),
        dict(fingerprintVersion=0),
        dict(recordId="another"),
        dict(checkedAt=ORIGINAL, lastSuccessfulAt=ORIGINAL),
    ],
)
def test_only_complete_checked_today_unchanged_fetches(case, change):
    case.monitor.update(change)
    assert case.run()[0]["needsReview"] == 1


@pytest.mark.parametrize(
    "change",
    [
        dict(capturedAt=ORIGINAL),
        dict(excerptHash="invalid"),
        dict(finalUrl=URL + "/redirect"),
        dict(contentHash="d" * 64),
        dict(truncated=True),
        _excerpt("Fall 2027: applications close 20 March 2027."),
        _excerpt(QUOTE + " Applications for Fall 2028 are now open."),
        dict(matchedTextAfter="2028-29 admissions will have a separate round."),
    ],
)
def test_snapshot_must_confirm_both_dates_without_new_cycle_signals(case, change):
    case.snapshot.update(change)
    assert case.run()[0]["needsReview"] == 1


@pytest.mark.parametrize(
    "issue",
    [
        "different-source",
        "missing-evidence",
        "missing-opening",
        "edited-scope",
        "pending-candidate",
        "missing-approval",
        "changed-fingerprint",
        "pending-alert",
        "catalogue-conflict",
        "hold",
    ],
)
def test_cannot_override_mixed_sources_approvals_or_conflicting_evidence(case, issue):
    if issue == "different-source":
        case.proof["evidence"].append(dict(sourceUrl=URL + "/more", excerpt=QUOTE))
    elif issue == "missing-evidence":
        del case.proof["evidence"]
    elif issue == "missing-opening":
        case.proof["evidence"][0]["excerpt"] = "Deadline: 20 March 2027."
    elif issue == "edited-scope":
        case.row["applicantCategories"] = ["other"]
    elif issue == "pending-candidate":
        new = case.row | dict(id="next", intake="Fall 2028")
        case.files[renewal.WINDOW_CANDIDATES_PATH]["items"].append(
            dict(status="pending", record=new)
        )
    elif issue == "missing-approval":
        case.files[renewal.WINDOW_CANDIDATES_PATH]["items"].clear()
    elif issue == "changed-fingerprint":
        case.proof["observations"]["one"] = "a" * 64
    elif issue == "pending-alert":
        case.files[renewal.REVIEW_QUEUE_PATH]["items"].append(
            dict(url=URL, status="pending")
        )
    elif issue == "catalogue-conflict":
        case.state["windows"]["other"] = dict(programmeId="msc", intake="Fall 2028")
    elif issue == "hold":
        case.reviews["one"] = SimpleNamespace(
            action="hold", university_id="school", source_url=URL, recheck_on=TODAY
        )
    assert case.run()[0]["needsReview"] == 1


def test_whole_schedule_requires_every_live_observation(case):
    second = case.row | dict(id="two", applicantCategories=["other"])
    case.proof["observations"]["two"] = observation_fingerprint(second)
    case.files[renewal.APPLICATIONS_PATH]["applications"].append(second)
    case.files[renewal.WINDOW_CANDIDATES_PATH]["items"].append(
        case.decision | dict(record=deepcopy(second))
    )
    case.files[renewal.APPLICATION_SOURCE_STATE_PATH]["applications"]["two"] = (
        case.monitor | dict(recordId="two")
    )
    assert case.run()[0]["needsReview"] == 1
    case.snapshots["two"] = case.snapshot | dict(recordId="two")
    assert case.run()[0]["renewed"] == 1
    second.update(closesAt=TODAY.isoformat(), deadlineSemantics="before")
    del case.snapshots["two"]
    report, _ = case.run()
    assert report["renewed"] == 1
    assert report["details"][0]["recordIds"] == ["one"]
    case.row.update(closesAt="2027-01-16")
    assert case.run()[0]["due"] == 0


def test_priority_uses_existing_retry_budget_and_skips_checked_or_expired_sources(case):
    def watches(previous=None, day=TODAY):
        return _rechecks(
            {}, [case.row], previous or {}, checks={"one": case.proof}, today=day
        )

    stamp = TODAY.isoformat()
    assert watches() == [{"url": URL, "recheckOn": stamp}]
    assert not watches(day=TODAY - timedelta(days=1))
    assert not watches(day=TODAY + timedelta(days=9))
    assert not watches({URL: case.monitor})
    urls = ["1", "2", "3", "4", URL]
    assert _select_urls(urls, 4, watches(), stamp) == {"1", "2", "3", URL}
    case.row.update(closesAt="2027-01-16")
    assert not watches()
