from __future__ import annotations

import hashlib
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from gradwindow.io import write_json
from gradwindow.masters_maintenance import trust_followups
from gradwindow.programme_adapters import ucl
from gradwindow.published_data_audit import (
    _published_window_identity,
    audit_published_data,
)
from gradwindow.source_monitor import _rechecks
from gradwindow.verified_sources import corroboration, load_checks
from gradwindow.window_reviews import observation_fingerprint

TODAY = date(2026, 12, 26)
STAMP = "2026-12-26T12:00:00Z"
UID = ucl.UNIVERSITY_ID
URL = ucl.CATALOG_URL.rstrip("/") + "/fine-art-ma"
NAME = "Fine Art MA"
PID = "ucl-fine-art-ma"
INTAKE = "September 2027"
RECORD = dict(
    id="fine",
    universityId=UID,
    scopeType="programme",
    scopeId=PID,
    opensAt="2026-10-19",
    closesAt="2027-01-05",
    applicantCategories=["all"],
    intake=INTAKE,
    round="Application period",
    sourceUrl=URL,
    applicationUrl=URL + "#apply",
)
BLOCK = dict(
    status="blocked", httpStatus=403, url=URL, recordId="fine", universityId=UID
)
PROOF = dict(
    method="official-course-panel",
    universityId=UID,
    sourceUrl=URL,
    programmeId=PID,
    title=NAME,
    intake=INTAKE,
    checkedAt=STAMP,
    reviewedBy="reviewer",
    periods={"all": ["2026-10-19", "2027-01-05"]},
    observations={"fine": observation_fingerprint(RECORD)},
)


def detail():
    label = "All applicants 19 Oct 2026 - 5 Jan 2027 Applications close at 5pm UK time"
    text = "Apply for this course"
    digest = hashlib.sha256("\n".join([NAME, INTAKE, label, text]).encode()).hexdigest()
    return dict(
        status="exact-windows",
        programmeId=PID,
        checkedAt=STAMP,
        attemptedAt=STAMP,
        intakes=[INTAKE],
        windowCount=1,
        deadlineText=label,
        applicationText=text,
        evidenceHash=digest,
    )


def catalog(entry=None):
    current = dict(id=PID, source_url=URL, available_intakes=[INTAKE], name=NAME)
    return dict(
        programmes={PID: dict(name=NAME, availableIntakes=[INTAKE])},
        adapterState=dict(
            catalogueCheckpoint=dict(catalogue=dict(programmes=[current])),
            detailMonitor={URL: entry} if entry else {},
        ),
    )


def test_source_checks_validate_both_main_and_supplemental_domains(tmp_path):
    path = tmp_path / "checks.json"
    write_json(path, dict(checks=[PROOF]))
    assert load_checks(path) == {"fine": PROOF}
    for checks in (
        [PROOF, PROOF],
        [PROOF | dict(evidence=[dict(sourceUrl="https://example.org")])],
        [PROOF | dict(sourceUrl="https://name@www.ucl.ac.uk/course")],
        [PROOF | dict(observations={})],
        [PROOF | dict(checkedAt="2026-12-26")],
    ):
        write_json(path, dict(checks=checks))
        with pytest.raises(ValueError):
            load_checks(path)


def test_detail_or_review_survives_only_a_blocked_generic_check():
    state = catalog(detail())
    assert corroboration(RECORD, state, BLOCK, None, TODAY) == dict(
        method="course-detail", checkedAt=STAMP, expiresOn="2027-01-25"
    )
    assert (
        corroboration(RECORD, catalog(), BLOCK, PROOF, TODAY)["method"]
        == "reviewed-page"
    )
    for change in [
        dict(httpStatus=404),
        dict(httpStatus=429),
        dict(status="error"),
        dict(changed=True),
        dict(changeDetected=True),
        dict(pendingContentHash="pending"),
        dict(recordId="other"),
        dict(url="https://example.org", requestedUrl=URL),
        dict(requestedUrl="https://example.org"),
    ]:
        assert not corroboration(RECORD, state, BLOCK | change, PROOF, TODAY)
    for change in [
        dict(scopeId="x"),
        dict(intake="September 2028"),
        dict(round="Late"),
        dict(closesAt="2027-01-06"),
        dict(applicantCategories=["requires-uk-study-visa"]),
        dict(applicationUrl=URL),
        dict(deadlineSemantics="before"),
    ]:
        assert not corroboration(RECORD | change, state, BLOCK, PROOF, TODAY)
    for change in [
        dict(title="Fine Art MFA"),
        dict(intake="September 2028"),
        dict(checkedAt="2026-12-27T02:00:00Z"),
        dict(checkedAt="2026-11-26T12:00:00Z"),
        dict(observations={"fine": "wrong"}),
        dict(periods={"all": ["2026-10-19", "2027-01-06"]}),
    ]:
        assert not corroboration(RECORD, catalog(), BLOCK, PROOF | change, TODAY)
    assert corroboration(
        RECORD, catalog(), BLOCK, PROOF | dict(checkedAt="2026-11-27T12:00:00Z"), TODAY
    )
    state["adapterState"]["catalogueCheckpoint"]["catalogue"]["programmes"] = []
    assert not corroboration(RECORD, state, BLOCK, PROOF, TODAY)


def test_blocked_retries_never_renew_or_revive_invalid_evidence():
    earlier = "2026-12-26T12:30:00+01:00"
    newer = "2026-12-26T11:30:00-01:00"
    failed = dict(status="fetch-failed", httpStatus=403, attemptedAt=newer)
    assert (
        corroboration(
            RECORD, catalog(failed | dict(lastExact=detail())), BLOCK, None, TODAY
        )["checkedAt"]
        == STAMP
    )
    for entry in (
        failed | dict(httpStatus=404),
        failed | dict(invalidatedAt=newer),
        failed | dict(invalidatedAt="unknown"),
        dict(status="needs-page-review", attemptedAt=newer),
        dict(status="dates-to-be-confirmed", attemptedAt=newer),
    ):
        assert not corroboration(RECORD, catalog(entry), BLOCK, PROOF, TODAY)
    assert corroboration(
        RECORD, catalog(failed | dict(invalidatedAt=earlier)), BLOCK, PROOF, TODAY
    )
    for change in [
        dict(status="needs-date-review"),
        dict(windowCount=2),
        dict(intakes=[]),
        dict(evidenceHash="old"),
        dict(checkedAt="2026-11-25T12:00:00Z"),
        dict(applicationText="modified"),
        dict(programmeId="other"),
    ]:
        assert not corroboration(RECORD, catalog(detail() | change), BLOCK, None, TODAY)
    state = catalog()
    state["windowBaseline"] = {_published_window_identity(RECORD): RECORD}
    assert not corroboration(RECORD, state, BLOCK, None, TODAY)


def test_holds_and_conflicts_take_priority(monkeypatch):
    state = catalog(detail())

    def audit():
        return audit_published_data(
            [RECORD],
            catalog_state={UID: state},
            adapter_health={UID: {"healthStatus": "ok"}},
            source_state={"fine": BLOCK},
            source_checks={},
            today=TODAY,
        )

    assert audit()["recordTrustStatuses"]["fine"] == "current"
    state["windows"] = {
        _published_window_identity(RECORD): RECORD | dict(closesAt="2027-01-09")
    }
    assert audit()["recordTrustStatuses"]["fine"] == "needs-review"
    assert audit()["corroboratedSources"] == {}
    del state["windows"]
    review = SimpleNamespace(
        action="hold", university_id=UID, source_url=URL, recheck_on=TODAY
    )
    monkeypatch.setattr(
        "gradwindow.published_data_audit.window_reviews", lambda _: {"fine": review}
    )
    assert audit()["recordTrustStatuses"]["fine"] == "needs-review"
    assert audit()["corroboratedSources"] == {}


def test_reviewed_schedule_requires_an_unchanged_complete_source_and_catalogue_gap():
    proof = PROOF | dict(
        method="reviewed-schedule",
        reason="Checked official calendar",
        evidence=[dict(sourceUrl=URL, excerpt="19 October 2026 to 5 January 2027")],
        monitorHash="same",
    )
    monitor = BLOCK | dict(
        status="ok", httpStatus=200, contentHash="same", checkedAt=STAMP
    )
    state = dict(
        programmes={PID: dict(parseStatus="no-deadline", name=NAME)},
        windowStatus="monitoring",
        windows={},
    )

    def check(mon=monitor, review=proof):
        return corroboration(RECORD, state, mon, review, TODAY, missing=True)

    assert check()["method"] == "reviewed-schedule"
    for change in [
        dict(truncated=True),
        dict(contentHash="changed"),
        dict(status="blocked"),
        dict(checkedAt="invalid"),
    ]:
        assert not check(monitor | change)
    assert not check(review=proof | dict(evidence=[]))
    state["programmes"][PID]["parseStatus"] = "parsed"
    assert not check()
    state["programmes"][PID]["parseStatus"] = "incomplete"
    row = dict(programmeId=PID, closesAt=RECORD["closesAt"], intake="Fall admission")
    state["windows"] = {"fall::all": row}
    assert not check()
    proof["partialIntake"] = "Fall admission"
    assert check()
    state["windows"] = {"fall::other": row}
    assert not check()
    state["windows"] = {"fall::all": row | dict(closesAt="2027-01-07")}
    assert not check()


def test_yearless_table_needs_a_matching_independent_schedule_and_one_exact_row():
    intake = "2027 (estimated cycle)"
    identity = _published_window_identity(RECORD | dict(intake=intake))
    row = dict(
        programmeId=PID,
        intake=intake,
        opensAt=RECORD["opensAt"],
        closesAt=RECORD["closesAt"],
        opensAtBasis="inferred-cycle-year",
        sourceUrl=ucl.CATALOG_URL,
    )
    monitor = BLOCK | dict(
        status="ok", httpStatus=200, contentHash="same", checkedAt=STAMP
    )
    proof = PROOF | dict(
        method="reviewed-schedule",
        reason="Checked official calendar",
        evidence=[dict(sourceUrl=URL, excerpt="19 October 2026 to 5 January 2027")],
        monitorHash="same",
        reviewedCatalogueRows={identity: row},
    )

    def check(rows, review=proof):
        state = dict(
            programmes={PID: dict(parseStatus="incomplete", name=NAME)},
            windows=rows,
        )
        return corroboration(RECORD, state, monitor, review, TODAY, missing=True)

    assert check({identity: row})["method"] == "reviewed-schedule"
    assert not check({identity: row}, None)
    assert not check({identity: row | dict(sourceUrl=ucl.CATALOG_URL + "/changed")})
    for change in (
        dict(opensAt="2026-10-20"),
        dict(closesAt="2027-01-06"),
        dict(deadlineSemantics="before"),
        dict(intake="2028 (estimated cycle)"),
        dict(opensAtBasis="official"),
        dict(sourceUrl=URL),
    ):
        rows = {identity: row | change}
        assert not check(rows, proof | dict(reviewedCatalogueRows=rows))
    for key in (identity + "x", identity.replace("Application period", "Round 2")):
        for rows in ({key: row}, {identity: row, key: row}):
            assert not check(rows, proof | dict(reviewedCatalogueRows=rows))


def test_reviewed_catalogue_source_must_also_be_official(tmp_path):
    proof = PROOF | dict(
        reviewedCatalogueRows={
            "row": {"sourceUrl": "https://untrusted.example.org/calendar"}
        }
    )
    path = tmp_path / "checks.json"
    write_json(path, {"checks": [proof]})
    with pytest.raises(ValueError, match="Untrusted verification source"):
        load_checks(path)


def test_reviewed_programme_must_be_bound_to_the_approved_catalogue_entry(tmp_path):
    programme = dict(id=PID, universityId=UID, name=NAME, sourceUrl=URL)
    proof = PROOF | dict(
        method="reviewed-schedule",
        curatedProgramme=programme,
        reason="Separate schedule",
        evidence=[dict(sourceUrl=URL, excerpt="19 October 2026 to 5 January 2027")],
        monitorHash="same",
    )
    path, approved = tmp_path / "checks.json", tmp_path / "programs.json"
    write_json(path, dict(checks=[proof]))
    write_json(approved, dict(programs=[programme]))
    loaded = load_checks(path, programs_path=approved)
    monitor = BLOCK | dict(
        status="ok", httpStatus=200, contentHash="same", checkedAt=STAMP
    )
    state = dict(programmes={}, windows={})

    def check():
        return corroboration(
            RECORD, state, monitor, loaded["fine"], TODAY, missing=True
        )

    assert check()
    state["windows"]["conflicting"] = dict(programmeId=PID)
    assert not check()
    state["windows"].clear()
    state["programmes"][PID] = dict(name=NAME, parseStatus="parsed")
    assert not check()
    write_json(approved, dict(programs=[programme | dict(name="New course")]))
    assert not load_checks(path, programs_path=approved)


def test_school_missing_openings_requires_an_individually_empty_course_and_both_dates():
    item = RECORD | dict(verifiedAt=TODAY.isoformat())
    monitor = BLOCK | dict(
        status="ok", httpStatus=200, contentHash="same", checkedAt=STAMP
    )
    evidence = [
        dict(sourceUrl=URL, excerpt="Applications due by 5 January 2027"),
        dict(sourceUrl=URL + "/apply", excerpt="Applications open on 19 October 2026"),
    ]
    proof = PROOF | dict(
        method="reviewed-schedule",
        reason="Opening and closing dates were checked separately.",
        evidence=evidence,
        monitorHash="same",
        reviewedPartialCatalogue=True,
    )
    course = dict(name=NAME, parseStatus="no-deadline", windowCount=0)
    state = dict(
        catalogueStatus="ok",
        programmes={PID: course},
        windowStatus="needs-opening-date",
        windows={"other": dict(programmeId="another")},
    )

    def check(proof_row=proof, **changes):
        return corroboration(
            item, state | changes, monitor, proof_row, TODAY, missing=True
        )

    assert check()
    assert not check(proof | dict(reviewedPartialCatalogue=False))
    assert not check(proof | dict(evidence=evidence[:1]))
    assert not check(
        proof | dict(evidence=[evidence[0], evidence[1] | dict(excerpt="October")])
    )
    assert not check(catalogueStatus="error")
    assert not check(programmes={PID: course | dict(windowCount=1)})
    assert not check(programmes={PID: course | dict(parseStatus="incomplete")})
    catalogue = {PID: course | dict(parseStatus="catalogue-only")}
    assert not check(programmes=catalogue)
    quote = dict(
        sourceUrl=URL, excerpt="Apply between 19 October 2026 and 5 January 2027"
    )
    assert check(proof | dict(evidence=[quote]), programmes=catalogue)
    assert not check(
        proof | dict(evidence=[quote | dict(sourceUrl=URL + "/other")]),
        programmes=catalogue,
    )
    assert not check(windows={"new": dict(programmeId=PID, closesAt="2027-01-06")})
    assert not check(windows=None)
    assert not check(programmes=None)
    split_date = [
        evidence[0] | dict(excerpt="5 January 2027. Apply from 19 October"),
        evidence[1] | dict(excerpt="2026"),
    ]
    assert not check(proof | dict(evidence=split_date))


def test_only_reviewed_earlier_general_deadlines_allow_new_sydney_course_year():
    from gradwindow.programme_adapters import sydney
    from gradwindow.verified_sources import _other_periods

    root = "https://www.sydney.edu.au/courses/courses/pc/master-of-example"
    item = dict(
        universityId=sydney.UNIVERSITY_ID,
        scopeId=PID,
        sourceUrl=root + ".html",
        intake="2028",
        applicantCategories=["international-students"],
        opensAt="2027-04-15",
        closesAt="2027-07-31",
    )
    program = dict(parseStatus="incomplete", windowCount=4)
    rows = {
        f"{PID}::Semester {i} 2027::General postgraduate deadline::{category}": dict(
            programmeId=PID,
            intake=f"Semester {i} 2027",
            opensAt=None,
            opensAtBasis=None,
            closesAt="2027-05-29",
            sourceUrl=sydney.DATES_URL,
        )
        for i in (1, 2)
        for category in ("international-students", "domestic-students")
    }
    table = dict(
        sourceUrl=root + ".model.json",
        excerpt=(
            "International applications Application dates Applications open - 15 April of the preceding year "
            "Applications close - 31 July of the preceding year"
        ),
    )
    meta = dict(
        sourceUrl=root + ".coredata.json",
        excerpt=(
            '"title":"Example" … "active":true … "published":true … "offeredYears":["2028"] … "coursePageSupportedYears":["2028"]'
        ),
    )

    def check(record=item, current=rows, evidence=None):
        proof = dict(
            title="Example",
            reviewedCatalogueRows=rows,
            evidence=evidence or [table, meta],
        )
        return _other_periods(record, program, list(current.items()), proof)

    assert check()
    assert not check(item | dict(opensAt="2027-04-16"))
    assert not check(item | dict(intake="2027"))
    assert not check(item | dict(applicantCategories=["domestic-students"]))
    assert not check(
        evidence=[table, meta | dict(excerpt=meta["excerpt"].replace("2028", "2027"))]
    )
    key = next(iter(rows))
    for change in (
        dict(opensAt="2026-09-01"),
        dict(intake="Semester 1 2028"),
        dict(sourceUrl=root),
    ):
        mutated = rows[key] | change
        assert not check(current=rows | {key: mutated})
        old = rows[key]
        rows[key] = mutated
        assert not check()
        rows[key] = old


def test_supplemental_review_rejects_any_unreviewed_or_conflicting_intake():
    item = RECORD | dict(verifiedAt=TODAY.isoformat())
    monitor = BLOCK | dict(
        status="ok", httpStatus=200, contentHash="same", checkedAt=STAMP
    )
    proof = PROOF | dict(
        method="reviewed-schedule",
        reason="Separate schedule",
        evidence=[dict(sourceUrl=URL, excerpt="19 October 2026 to 5 January 2027")],
        monitorHash="same",
    )
    program = dict(name=NAME, parseStatus="no-deadline")
    state = dict(
        programmes={PID: program},
        windowStatus="partial",
        windows={"other": dict(programmeId="another")},
    )

    def check():
        return corroboration(item, state, monitor, proof, TODAY, missing=True)

    assert not check()
    proof["reviewedPartialCatalogue"] = True
    assert check()
    program["parseStatus"] = "parsed"
    earlier = dict(
        programmeId=PID, intake="Spring 2027", closesAt="2026-09-01", sourceUrl=URL
    )
    state["windows"] = {"spring": earlier}
    assert not check()
    proof["reviewedCatalogueRows"] = {"spring": earlier.copy()}
    assert check()
    earlier["closesAt"] = "2026-09-02"
    assert not check()
    for change in [
        dict(closesAt=item["opensAt"]),
        dict(intake=INTAKE),
        dict(sourceUrl="another"),
    ]:
        proof["reviewedCatalogueRows"] = state["windows"] = {"spring": earlier | change}
        assert not check()
    program["parseStatus"] = "recurring-policy"
    policy = dict(
        programmeId=PID,
        intake=INTAKE,
        opensAt=item["opensAt"],
        closesAt=item["closesAt"],
        opensAtBasis="official-recurring-policy",
    )
    proof["reviewedCatalogueRows"] = state["windows"] = {"policy": policy}
    assert check()
    policy["opensAt"] = "2026-10-20"
    assert not check()


def test_followup_retains_dated_holds_and_surfaces_new_exclusions():
    review = SimpleNamespace(
        action="hold", source_url=URL, recheck_on=TODAY + timedelta(days=1)
    )
    alerts = {"fine": review}
    assert _rechecks({}, [RECORD], {}, alerts) == [
        dict(url=URL, recheckOn="2026-12-27")
    ]
    assert not _rechecks(
        {}, [RECORD], {URL: dict(checkedAt="2026-12-27T01:00:00Z")}, alerts
    )
    trust = {"fine": "needs-review", "second": "source-unavailable", "old": "stale"}
    followups = trust_followups(
        [
            RECORD,
            RECORD | dict(id="second"),
            RECORD | dict(id="old", closesAt="2026-12-26", deadlineSemantics="before"),
        ],
        {UID},
        trust,
        alerts,
        TODAY,
    )
    assert [(x["recordId"], x["reviewedHold"], x["recheckOn"]) for x in followups] == [
        ("second", False, "2026-12-26"),
        ("fine", True, "2026-12-27"),
    ]
