from __future__ import annotations

import gzip
import json
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

from gradwindow.frontend import (
    _glasgow_round_condition,
    _last_reviewed_deadlines,
    _official_cutoff,
    _reviewed_cutoff,
    build_deadline_index,
    build_frontend_payloads,
    build_programme_index,
    write_programme_indexes,
)
from gradwindow.io import read_json
from gradwindow.paths import (
    APPLICATIONS_PATH,
    PREDICTIONS_PATH,
    PROGRAMS_PATH,
    UNIVERSITIES_PATH,
)

ROOT = Path(__file__).resolve().parents[1]


def test_late_eastern_cutoff_remains_available_for_client_filtering_after_utc_midnight():
    from gradwindow.frontend import _in_initial_bundle

    row = {
        "universityId": "massachusetts-institute-of-technology-mit",
        "dataStatus": "official",
        "opensAt": "2026-12-01",
        "closesAt": "2027-01-07",
        "applicantCategories": ["all"],
        "round": "Main deadline",
        "evidence": "Application deadline: January 7, 2027 at 11:59 PM Eastern Time.",
    }
    assert _in_initial_bundle(row, date(2027, 1, 8))
    assert not _in_initial_bundle(row, date(2027, 1, 9))
    assert not _in_initial_bundle(row | {"evidence": ""}, date(2027, 1, 8))
    assert not _in_initial_bundle(row | {"dataStatus": "predicted"}, date(2027, 1, 8))
    assert not _in_initial_bundle(
        row | {"deadlineSemantics": "before"}, date(2027, 1, 7)
    )


def test_official_helsinki_and_delft_cutoffs_require_specific_evidence():
    period = "Application period Begins: 05 Jan 2027 at 08:00 (UTC+02:00) Ends: 19 Jan 2027 at 23:59 (UTC+02:00)"
    helsinki = {
        "dataStatus": "official",
        "universityId": "university-of-helsinki",
        "applicantCategories": ["all"],
        "round": "International Master's application period",
        "sourceUrl": "https://www.helsinki.fi/en/degree-programmes/computer-science-masters-programme",
        "opensAt": "2027-01-05",
        "closesAt": "2027-01-19",
        "intake": "Autumn 2027",
        "evidence": period,
    }
    delft = {
        "dataStatus": "official",
        "universityId": "delft-university-of-technology",
        "applicantCategories": ["international-diploma-eu-efta"],
        "round": "EU/EFTA MSc deadline",
        "sourceUrl": "https://www.tudelft.nl/en/education/programmes/masters/aubs/msc-architecture-urbanism-and-building-sciences/admission-and-application/non-dutch-bsc-degree",
        "opensAt": "2026-10-15",
        "closesAt": "2027-04-01",
        "intake": "September 2027",
        "evidence": "Non-Dutch BSc degree. EU/EFTA nationals. Deadline is 1 April 2027 (23:59 CEST).",
    }
    for record in (helsinki, delft):
        assert _official_cutoff(record) == "23:59+02:00"
        for change in (
            {"closesAt": "2027-04-02"},
            {"intake": "Autumn 2028"},
            {"applicantCategories": ["international-students"]},
            {"deadlineSemantics": "before"},
            {"dataStatus": "predicted"},
            {"evidence": record["evidence"] * 2},
            {"sourceUrl": "https://other.edu/"},
        ):
            assert _official_cutoff(record | change) is None
    assert (
        _official_cutoff(helsinki | {"evidence": period.replace("23:59", "15:00")})
        == "15:00+02:00"
    )


def test_glasgow_conditions_require_matching_official_evidence():
    item = {
        "dataStatus": "official",
        "universityId": "university-of-glasgow",
        "sourceUrl": "https://www.gla.ac.uk/postgraduate/taught/space-science/",
        "evidence": "prospective students are only allowed to apply to each programme once per year.",
    }
    note = _glasgow_round_condition(item)
    assert "once" in note["shortText"] and "ATAS" not in note["text"]
    for change in (
        {"dataStatus": "predicted"},
        {"evidence": ""},
        {"sourceUrl": "https://example.com/"},
    ):
        assert _glasgow_round_condition(item | change) is None
    item["evidence"] += " apply for an ATAS certificate immediately, unless exempt"
    assert "收到录取" in _glasgow_round_condition(item)["textZh"]


def test_official_cutoff_requires_matching_date_column_and_verification():
    row = dict(
        dataStatus="official",
        universityId="city-university-of-hong-kong",
        closesAt="2027-03-31",
        applicantCategories=["cityu-non-local"],
        evidence="Non-Local application deadline 2027/03/31 11:59:00 HKT (app_deadline_nl).",
    )
    assert _official_cutoff(row) == "11:59+08:00"
    for change in (
        {"dataStatus": "predicted"},
        {"closesAt": "2028-03-31"},
        {"applicantCategories": ["cityu-local"]},
        {"evidence": row["evidence"].replace("_nl", "")},
        {"evidence": row["evidence"] + " " + row["evidence"]},
    ):
        assert _official_cutoff(row | change) is None


def test_reviewed_eastern_time_requires_the_exact_main_deadline():
    row = dict(
        dataStatus="official",
        universityId="massachusetts-institute-of-technology-mit",
        closesAt="2027-01-07",
        applicantCategories=["all"],
        round="Main deadline",
        evidence="Application deadline: January 7, 2027 at 11:59 PM Eastern Time.",
    )
    assert _official_cutoff(row) == "23:59-05:00"
    for change in (
        {"dataStatus": "predicted"},
        {"round": "Round 2"},
        {"closesAt": "2028-01-07"},
        {"applicantCategories": ["international-students"]},
        {"evidence": row["evidence"].replace("Application", "Reference")},
        {"evidence": row["evidence"] + " January 7, 2027"},
        {
            "evidence": row["evidence"].replace("January", "June"),
            "closesAt": "2027-06-07",
        },
    ):
        assert _official_cutoff(row | change) is None


def test_deadline_only_does_not_use_the_reference_deadline_time():
    source = "https://example.edu/masters"
    text = "The application deadline is January 15, 2027, at 11:59 PM ET."
    row = dict(
        sourceUrl=source,
        round="Main deadline",
        closesAt="2027-01-15",
        evidence=[dict(sourceUrl=source, excerpt=text)],
    )
    assert _reviewed_cutoff(row) == "23:59-05:00"
    assert _reviewed_cutoff(row | {"round": "Round 2"}) is None
    assert _reviewed_cutoff(row | {"closesAt": "2027-01-16"}) is None
    row["evidence"][0]["excerpt"] = text.replace("application", "reference")
    assert _reviewed_cutoff(row) is None


def test_reviewed_cest_deadline_requires_unambiguous_april_wording():
    source = "https://www.tudelft.nl/msc"
    evidence = {
        "sourceUrl": source,
        "excerpt": "Deadline is 1 April 2027 (23:59 CEST).",
    }
    row = dict(
        universityId="delft-university-of-technology",
        closesAt="2027-04-01",
        round="Main MSc deadline",
        sourceUrl=source,
        evidence=[evidence],
    )
    assert _reviewed_cutoff(row) == "23:59+02:00"
    evidence["excerpt"] = "Deadline is 15 January 2027 (23:59 CEST)."
    assert _reviewed_cutoff(row | {"closesAt": "2027-01-15"}) is None


def test_frontend_payload_is_compact_complete_and_trust_preserving(
    tmp_path: Path,
) -> None:
    quarantined_id = read_json(APPLICATIONS_PATH)["applications"][0]["id"]
    frontend, closed, details = build_frontend_payloads(
        date(2026, 8, 14),
        tracker_dir=tmp_path,
        published_audit={
            "recordTrustStatuses": {quarantined_id: "needs-review"},
        },
    )
    initial_rows = frontend["records"]["rows"]
    board = read_json(tmp_path / "frontend-board.json")
    supplement = read_json(tmp_path / "frontend-supplement.json")
    for payload in (frontend, board):
        bundle = payload["records"]
        assert bundle["version"] == 5
        assert bundle["rows"][0][6] == 0
        assert len(bundle["dictionaries"]["dates"]) < len(bundle["rows"])
    for payload in (supplement, closed):
        assert payload["records"]["version"] == 4
        assert "dates" not in payload["records"]["dictionaries"]
    assert board["records"]["dictionaries"]["statuses"] == ["official"]
    assert "official" not in supplement["records"]["dictionaries"]["statuses"]
    assert board["universities"] == frontend["universities"]
    graduate_ids = [
        school["id"]
        for school in read_json(UNIVERSITIES_PATH)["universities"]
        if not school.get("undergraduateOnly")
    ]
    assert [school["id"] for school in frontend["universities"]] == graduate_ids
    assert frontend["meta"]["recordCount"] == len(graduate_ids)
    assert board["meta"] == frontend["meta"]
    # The same ID must survive every transport, including the split used by
    # official-only views, or favourites and calendar event UIDs will drift.
    script = """
        import {decodeRecordBundle} from './web/frontend-data.js';
        import {readFileSync} from 'node:fs';
        const bundles = JSON.parse(readFileSync(0, 'utf8'));
        const dates = bundles.map(b => decodeRecordBundle(b, []).map(r =>
          [r.id, r.opensAt, r.closesAt, r.verifiedAt, r.policyCheckedAt]
        ));
        console.log(JSON.stringify(dates));
    """
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT,
        input=json.dumps([p["records"] for p in (frontend, board, supplement, closed)]),
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    decoded_bundles = json.loads(result.stdout)
    active, official, additional, archived = decoded_bundles
    assert active == official + additional
    restored = {item[0]: item[1:] for item in active + archived}
    for row in read_json(APPLICATIONS_PATH)["applications"]:
        assert restored[row["id"]] == [
            row.get(key)
            for key in ("opensAt", "closesAt", "verifiedAt", "policyCheckedAt")
        ]
    active_ids, board_ids, supplement_ids, closed_ids = (
        [row[0] for row in bundle] for bundle in decoded_bundles
    )
    assert active_ids == board_ids + supplement_ids
    ids = active_ids + closed_ids
    assert len(ids) == len(set(ids))
    assert {x["id"] for x in read_json(APPLICATIONS_PATH)["applications"]} <= set(ids)
    assert {x["id"] for x in read_json(PREDICTIONS_PATH)["predictions"]} <= set(ids)
    assert (tmp_path / "frontend-board.json").stat().st_size < len(
        json.dumps(frontend, ensure_ascii=False).encode()
    ) * 0.75
    closed_rows = closed["records"]["rows"]

    assert len(initial_rows) + len(closed_rows) == (
        frontend["meta"]["officialCount"]
        + frontend["meta"]["predictionCount"]
        + frontend["meta"]["recurringCount"]
    )
    trust_dictionary = closed["records"]["dictionaries"]["trustStatuses"]
    trusted_closed_rows = sum(
        trust_dictionary[row[18]] == "current" for row in closed_rows
    )
    assert trusted_closed_rows == frontend["meta"]["statusCounts"]["closed"]
    assert (
        len(json.dumps(frontend, ensure_ascii=False, separators=(",", ":")).encode())
        < 2_500_000
    )
    assert frontend["rankings"]["rankings"]["the"]["available"] is True
    assert frontend["rankings"]["rankings"]["arwu"]["available"] is True
    assert frontend["rankings"]["rankings"]["usnews"]["available"] is False
    assert frontend["rankings"]["rankings"]["usnews"]["rows"] == []
    adapter_health = frontend["meta"]["adapterHealth"]
    assert adapter_health["updatedAt"]
    assert adapter_health["summary"]["totalAdapters"] == 302
    assert 0 <= adapter_health["summary"]["healthyAdapters"] <= 302
    assert details
    assert any(
        item.get("evidence")
        for payload in details.values()
        for item in payload["records"]
    )

    dictionaries = frontend["records"]["dictionaries"]
    sample = initial_rows[0]
    assert dictionaries["urls"][sample[8]].startswith("http")
    assert dictionaries["urls"][sample[9]].startswith("http")
    quarantine_bundle, decoded = (
        (frontend["records"], active_ids)
        if quarantined_id in active_ids
        else (closed["records"], closed_ids)
    )
    quarantined_row = quarantine_bundle["rows"][decoded.index(quarantined_id)]
    assert (
        quarantine_bundle["dictionaries"]["trustStatuses"][quarantined_row[18]]
        == "needs-review"
    )
    assert frontend["meta"]["trustStatusCounts"]["needs-review"] == 1
    assert frontend["meta"]["trustedOfficialCount"] == (
        frontend["meta"]["officialCount"] - 1
    )


def test_deadline_index_preserves_scope_and_only_uses_recorded_intakes():
    programs = {p["id"]: p for p in read_json(PROGRAMS_PATH)["programs"][:3]}
    first, second, other = programs
    deadlines = [
        {"programmeId": first, "intake": "September 2027", "opensAt": None},
        {"programmeId": first, "intake": "October 2027", "opensAt": None},
        {"programmeId": second, "intake": "2027–2028", "opensAt": None},
    ]
    payload = build_deadline_index(deadlines, programs, {first: {}, other: {}})
    assert payload["programmeIndex"]["guidance"] == {first: {}}
    assert {r[0] for r in payload["programmeIndex"]["rows"]} == {first, second}
    assert len(payload["programmeIndex"]["rows"]) == 2
    records = payload["deadlines"]
    assert records[0]["intakeDetails"]["term"] == "fall"
    assert records[1]["intakeDetails"]["startMonth"] == 10
    assert records[2]["intakeDetails"]["academicYearEnd"] == 2028
    assert records[2]["intake"] == "2027–2028"
    assert all(r["opensAt"] is None and "intakeDetails" not in r for r in deadlines)


def test_winter_deadlines_require_an_explicit_zone_for_the_verified_day():
    from gradwindow.frontend import _reviewed_cutoff

    def cutoff(text, day="2027-01-05"):
        return _reviewed_cutoff(
            {
                "round": "Round 2",
                "sourceUrl": "https://example.edu/",
                "closesAt": day,
                "evidence": [{"sourceUrl": "https://example.edu/", "excerpt": text}],
            }
        )

    assert cutoff("January 5, 2027 at 11:59pm (PT)") == "23:59-08:00"
    assert cutoff("January 5, 2027 at 11:59pm") is None
    assert cutoff("January 5, 2027. Decision January 7, 2027 at 11:59pm (PT)") is None
    assert (
        cutoff("February 5, 2027 3:00 p.m. ET on the deadline date.", "2027-02-05")
        == "15:00-05:00"
    )
    assert (
        cutoff("April 5, 2027 3:00 p.m. EST on the deadline date.", "2027-04-05")
        is None
    )
    assert cutoff("Round 1: January 5, 2027 at 11:59 PM Eastern Time") is None
    assert cutoff("Round 2: January 5, 2027 at 11:59 PM Eastern Time") == "23:59-05:00"


def test_uk_clock_requires_the_matching_part_time_mba_submission():
    url = "https://www.imperial.ac.uk/business-school/study/mba/executive-mba/"
    clock = "All deadlines provided below are by 23:59 (UK time) on the date listed."
    submission = "Admissions round 1 for January 2028 entry Open Application submission 16 March 2027"
    evidence = [
        dict(sourceUrl=url, excerpt=s) for s in (submission, clock, "Work experience")
    ]
    item = dict(
        universityId="imperial-college-london",
        programmeId="imperial-executive-mba-mba",
        applicantCategories=["does-not-require-uk-study-visa"],
        sourceUrl=url,
        intake="January 2028",
        round="Round 1",
        closesAt="2027-03-16",
        evidence=evidence,
    )
    assert _reviewed_cutoff(item) == "23:59+00:00"
    for change in (
        {"programmeId": "imperial-full-time-mba-mba"},
        {"applicantCategories": ["all"]},
        {"round": "Round 2"},
        {"closesAt": "2027-03-17"},
        {"intake": "September 2027"},
        {"evidence": evidence[:1] + evidence[2:]},
        {"evidence": evidence[:2] + [dict(sourceUrl=url, excerpt="11:00 UK time")]},
        {"evidence": evidence[:2] + evidence[:1]},
    ):
        assert _reviewed_cutoff(item | change) is None


def test_uk_clock_matches_only_the_reviewed_intake_submission_and_round():
    url = "https://www.imperial.ac.uk/business-school/study/masters/finance/"
    clock = "You should submit your application by 23.59 UK time on the day of the application deadline."
    submission = (
        "Admissions round 4 for August 2027 entry Application submission 28 April 2027"
    )
    item = dict(
        universityId="imperial-college-london",
        sourceUrl=url,
        intake="August 2027",
        round="Round 4",
        closesAt="2027-04-28",
        evidence=[dict(sourceUrl=url, excerpt=s) for s in (clock, submission)],
    )
    assert _reviewed_cutoff(item) == "23:59+01:00"
    for change in (
        {"intake": "August 2028"},
        {"round": "Round 3"},
        {"closesAt": "2027-04-27"},
        {"deadlineSemantics": "before"},
        {"evidence": [item["evidence"][1]]},
        {
            "evidence": [
                item["evidence"][0],
                dict(
                    sourceUrl=url, excerpt=submission.replace("submission", "decision")
                ),
            ]
        },
        {
            "evidence": [
                {**item["evidence"][0], "sourceUrl": url + "other"},
                item["evidence"][1],
            ]
        },
    ):
        assert _reviewed_cutoff(item | change) is None
    ox = dict(
        universityId="university-of-oxford",
        programmeId="a-full-time",
        round="Final application deadline",
        sourceUrl="https://www.ox.ac.uk/course",
        intake="October 2027",
        closesAt="2027-01-06",
        evidence=[
            dict(
                sourceUrl="https://www.ox.ac.uk/course",
                excerpt="Full time. 12:00 midday UK time on 6 January 2027. Final application deadline for entry in 2027-28.",
            )
        ],
    )
    assert _reviewed_cutoff(ox) == "12:00+00:00"
    for change in (
        {"programmeId": "a-part-time"},
        {"intake": "October 2026"},
        {"round": "Early"},
    ):
        assert _reviewed_cutoff(ox | change) is None


@pytest.mark.parametrize(
    ("applied", "stage", "day", "written", "expected"),
    [
        (False, 2, "2027-01-06", "Wednesday 6 January 2027", "23:59+00:00"),
        (False, 3, "2027-03-03", "Wednesday 3 March 2027", "23:59+00:00"),
        (True, 2, "2027-01-06", "Wednesday 6 January 2027", "23:59+00:00"),
        (True, 3, "2027-03-03", "Wednesday 3 March 2027", "23:59+00:00"),
        (True, 4, "2027-05-19", "Wednesday 19 May 2027", "23:59+01:00"),
        (True, 5, "2027-07-02", "Friday 2 July 2027", "23:59+01:00"),
    ],
)
def test_oxford_finance_clock_is_scoped_to_reviewed_entry_stages(
    applied, stage, day, written, expected
):
    course = "applied-financial-economics" if applied else "financial-economics"
    url = f"https://www.sbs.ox.ac.uk/programmes/degrees/msc-{course}"
    mode = "part-time" if applied else "full-time"
    line = dict(sourceUrl=url, excerpt=f"Stage {stage}: {written}")
    schedule = (
        "2027 entry deadlines (11.59pm UK time): Stage 1: Wednesday 21 October 2026 "
        "Stage 2: Wednesday 6 January 2027 Stage 3: Wednesday 3 March 2027"
    )
    if applied:
        schedule += " Stage 4: Wednesday 19 May 2027 Stage 5: Friday 2 July 2027"
    header = dict(sourceUrl=url, excerpt=schedule)
    item = dict(
        universityId="university-of-oxford",
        programmeId=f"oxford-{course}-msc-{mode}",
        sourceUrl=url,
        applicationUrl="https://apply.sbs.ox.ac.uk/apply/",
        intake="August 2027" if applied else "September 2027",
        applicantCategories=["all"],
        round=f"Stage {stage}",
        closesAt=day,
        deadlineSemantics="on",
        reviewedBy="reviewer",
        dataStatus="deadline-only",
        evidence=[line, header],
    )
    assert _reviewed_cutoff(item) == expected
    kira = "Kira and recommendation deadlines (11.59pm UK time):"
    other = {"sourceUrl": url + "/other"}
    assessment = line | {"excerpt": "Stage 3: Wednesday 10 March 2027"}
    for change in (
        {"universityId": "other"},
        {"programmeId": "oxford-other-msc-full-time"},
        {"applicationUrl": url},
        {"intake": "September 2027" if applied else "August 2027"},
        {"applicantCategories": ["international-students"]},
        {"round": "Stage 1"},
        {"closesAt": "2027-03-10"},
        {"deadlineSemantics": "before"},
        {"dataStatus": "official"},
        {"reviewedBy": ""},
        {"evidence": [line]},
        {"evidence": [header, line]},
        {"evidence": [line | {"excerpt": line["excerpt"] + " at noon"}, header]},
        {"evidence": [line, header | {"excerpt": kira}]},
        {"evidence": [line, header | {"excerpt": schedule.split(" Stage ")[0]}]},
        {"evidence": [line, header | {"excerpt": schedule + " " + kira}]},
        {"evidence": [line, header | other]},
        {"evidence": [line, header, line | other]},
        other | {"evidence": [line | other, header | other]},
        # The assessment table uses the same stage labels, one week later.
        {
            "round": "Stage 3",
            "closesAt": "2027-03-10",
            "evidence": [assessment, header],
        },
    ):
        assert _reviewed_cutoff(item | change) is None
    if not applied:
        part_time_only = {
            "round": "Stage 4",
            "closesAt": "2027-05-19",
            "evidence": [line | {"excerpt": "Stage 4: Wednesday 19 May 2027"}, header],
        }
        assert _reviewed_cutoff(item | part_time_only) is None


def test_kcl_requirements_clock_needs_same_course_intake_fee_status_and_mode():
    course = "https://www.kcl.ac.uk/study/postgraduate-taught/courses/example-msc"
    url = course + "/requirements"
    fee = "Overseas (international) fee status: 16 July 2029 (23:59 UK time)"
    row = dict(
        universityId="king-s-college-london-kcl",
        programmeId="kcl-example-msc",
        sourceUrl=url,
        applicationUrl="https://apply.kcl.ac.uk/",
        intake="September 2029",
        applicantCategories=["uk-overseas-fee-status"],
        round="Final application deadline",
        closesAt="2029-07-16",
        deadlineSemantics="on",
        reviewedBy="reviewer",
        dataStatus="deadline-only",
    )

    def check(text=fee, mode=None, **changes):
        intake = changes.get("intake", row["intake"])
        line = dict(sourceUrl=url, excerpt=text)
        entry = dict(sourceUrl=course, excerpt='"entryTitle":"September 2029"')
        if intake.startswith("January"):
            entry = dict(
                sourceUrl=url,
                excerpt=f"{intake} intake We will open applications for {intake}",
            )
        evidence = [line, entry]
        if mode:
            evidence.append(dict(sourceUrl=url, excerpt=mode))
        return _reviewed_cutoff(row | {"evidence": evidence} | changes)

    assert check() == "23:59+01:00"
    full = "Full-time final application deadline"
    campus = "On-campus final application deadline"
    assert check(mode="Full-time MSc", round=full) == "23:59+01:00"
    assert check(mode="Face-to-face (Full-time)", round=campus) == "23:59+01:00"
    distance = "The final application deadline is on 16 July 2029 (23:59 UK time)"
    mode = "Distance Learning Our first application deadline"
    remote = dict(
        round="Distance learning final application deadline",
        applicantCategories=["all"],
    )
    assert check(distance, mode, **remote) == "23:59+01:00"
    assert check(distance, **remote) is None
    assert check(fee, mode, **remote) is None
    assert check(distance, mode, round="Final application deadline") is None
    home = dict(
        intake="January 2030",
        closesAt="2029-11-15",
        applicantCategories=["uk-home-fee-status"],
    )
    home_text = "Home fee status: 15 November 2029 (23:59 UK time)"
    assert check(home_text, **home) == "23:59+00:00"
    assert check(home_text, **(home | {"intake": "January 2031"})) is None
    for change in (
        {"applicantCategories": ["uk-home-fee-status"]},
        {"applicantCategories": ["requires-uk-study-visa"]},
        {"programmeId": "kcl-other-msc"},
        {"sourceUrl": url.replace("kcl.ac.uk", "kcl.ac.uk.invalid")},
        {"intake": "September 2030"},
        {"round": "First application deadline"},
        {"round": "Full-time final application deadline"},
        {"closesAt": "2029-07-17"},
        {"deadlineSemantics": "before"},
        {"reviewedBy": ""},
    ):
        assert check(**change) is None
    assert check(fee.split(" (23:")[0]) is None
    assert check(fee + " or 12:00 UK time") is None
    assert check(mode="Full-time MSc") is None
    assert check(fee, "Full-time MSc", round=campus) is None
    mixed = [
        dict(sourceUrl=url, excerpt=fee),
        dict(sourceUrl=course + "-other", excerpt='"entryTitle":"September 2029"'),
    ]
    assert check(evidence=mixed) is None
    assert check(evidence=[*mixed, *mixed]) is None


def test_uk_local_cutoff_follows_daylight_saving_and_requires_the_correct_round():
    from gradwindow.frontend import _reviewed_cutoff

    def check(day, text):
        return _reviewed_cutoff(
            {
                "closesAt": day,
                "round": "First application deadline",
                "sourceUrl": "course",
                "evidence": [{"sourceUrl": "course", "excerpt": text}],
            }
        )

    winter = "Our first application deadline is on 9 March 2027 (23:59 UK time)."
    summer = "Our first application deadline is on 17 August 2027 (23:59 UK time)."
    assert check("2027-03-09", winter) == "23:59+00:00"
    assert check("2027-08-17", summer) == "23:59+01:00"
    assert check("2027-08-17", summer.replace("first", "final")) is None
    assert check("2027-08-17", summer + summer) is None


def test_reviewed_phase_table_rejects_interview_day_and_generic_exclusive_wording():
    from gradwindow.reviewed_deadlines import explicit_hk_cutoff

    passage = (
        "Application Deadline (23:59 HK Time) Interview Notification By* "
        "Phase 0 1 Oct 11 2026 Nov 11 2026 Phase 0 2 Nov 29 2026 Dec 29 2026 "
        "Phase 0 3 Jan 10 2027 Feb 10 2027 Phase 0 4 Feb 28 2027 Mar 28 2027"
    )
    r = {
        "sourceUrl": "programme",
        "closesAt": "2027-02-28",
        "evidence": [{"sourceUrl": "programme", "excerpt": passage}],
    }
    assert explicit_hk_cutoff(r)
    assert not explicit_hk_cutoff({**r, "closesAt": "2027-03-28"})
    assert not explicit_hk_cutoff({**r, "deadlineSemantics": "before"})
    assert not explicit_hk_cutoff({**r, "sourceUrl": "other"})


def test_cutoff_checks_the_named_applicant_and_full_time_tab():
    from gradwindow.frontend import _reviewed_cutoff

    def timed(label, excerpt, category="hku-local", mode="FT"):
        source = f"https://example.edu/course?mode={mode}"
        return _reviewed_cutoff(
            {
                "round": label,
                "closesAt": "2027-05-30",
                "sourceUrl": source,
                "applicantCategories": [category],
                "evidence": [{"sourceUrl": source, "excerpt": excerpt}],
            }
        )

    note = "Round 2 (Main): Local applicants: May 30, 2027 (12:00 noon GMT+8)"
    assert timed("Round 2 (Main)", note) == "12:00+08:00"
    assert timed("Round 2 (Main)", note, "hku-non-local") is None
    assert timed("Round 2 (Main)", note.replace("GMT+8", "GMT-8")) is None
    note = "Non-local Students: 12:00 noon (GMT +8), May 30, 2027"
    assert timed("Local Students", note) is None
    assert timed("Full-time Non-local Students", note, "hku-non-local") == "12:00+08:00"
    assert timed("Full-time Non-local Students", note, "hku-non-local", "PT") is None


def test_reviewed_cutoff_requires_one_primary_matching_round_and_date():
    program = read_json(PROGRAMS_PATH)["programs"][0]
    programs = {program["id"]: program}
    source = program["sourceUrl"]
    excerpt = (
        "Round 1 (Main): 12:00 noon (GMT +8), January 04, 2027 "
        "Round 2 (Clearing): April 09, 2027"
    )
    primary = {"sourceUrl": source, "excerpt": excerpt}
    row = {
        "programmeId": program["id"],
        "universityId": program["universityId"],
        "intake": "September 2027",
        "round": "Round 1 (Main)",
        "closesAt": "2027-01-04",
        "sourceUrl": source,
        "evidence": [primary],
    }
    other_round = {**row, "round": "Round 2 (Clearing)", "closesAt": "2027-04-09"}
    ambiguous = {**primary, "excerpt": excerpt + " Other: 16:00, January 4, 2027"}
    untimed = {**row, "evidence": [ambiguous]}
    records = build_deadline_index(
        [
            row,
            other_round,
            untimed,
            {**row, "round": "Round 2 (Clearing)"},
            {**row, "deadlineSemantics": "before"},
            {
                **row,
                "evidence": [{**primary, "sourceUrl": "https://example.edu/other"}],
            },
            {
                **row,
                "evidence": [
                    {**primary, "excerpt": excerpt.replace("GMT +8", "GMT -8")}
                ],
            },
        ],
        programs,
        {},
    )["deadlines"]
    assert records[0]["cutoffTime"] == "12:00+08:00"
    assert "cutoffTime" not in row
    assert all("cutoffTime" not in record for record in records[1:])
    uid = row["universityId"]
    assert _last_reviewed_deadlines([row], programs)[uid] == "2027-01-04T12:00+08:00"
    for same_day in ([row, untimed], [untimed, row]):
        assert _last_reviewed_deadlines(same_day, programs)[uid] == "2027-01-04"
    assert _last_reviewed_deadlines([other_round, row], programs)[uid] == "2027-04-09"


def test_school_catalogues_share_full_index_rows_and_isolate_guidance(tmp_path):
    first = {
        "id": "alpha-msc",
        "universityId": "alpha",
        "name": "Computer Science",
        "sourceUrl": "https://example.edu/msc",
        "applicationUrl": "https://example.edu/apply",
        "programmeGroupId": "stem",
        "inheritsWindowFrom": "stem",
        "admissionStatus": "paused",
    }
    second = {**first, "id": "beta-msc", "universityId": "beta"}
    rows = [first, second]
    guidance = {p["id"]: {"kind": "general-calendar"} for p in rows}
    write_programme_indexes(tmp_path, ["alpha", "beta", "empty"], rows, guidance)
    assert read_json(tmp_path / "programme-index.json") == {
        **build_programme_index(rows),
        "guidance": guidance,
    }
    for uid in ["alpha", "beta", "empty"]:
        school_rows = [p for p in rows if p["universityId"] == uid]
        assert read_json(tmp_path / "catalogue" / f"{uid}.json") == {
            **build_programme_index(school_rows),
            "universityId": uid,
            "guidance": {p["id"]: guidance[p["id"]] for p in school_rows},
        }


def test_school_catalogue_rejects_invalid_paths(tmp_path):
    with pytest.raises(ValueError, match="Invalid school catalogue"):
        write_programme_indexes(tmp_path, ["../other"], [], {})
    assert not (tmp_path / "other.json").exists()


def test_compact_search_preserves_ids_scope_aliases_and_expiry(tmp_path):
    programmes = read_json(PROGRAMS_PATH)["programs"]
    schools = {p["universityId"] for p in programmes}
    fixture = {
        **programmes[0],
        "id": "example-accounting-and-finance-msc",
        "name": "会计 (Accounting and Finance)",
        "admissionStatus": "paused",
        "programmeGroupId": "shared-group",
    }
    programmes.extend([fixture, {**fixture, "id": "unrelated-id"}])
    guidance = {
        fixture["id"]: {"verifiedAt": "2026-12-22", "reviewThrough": "2026-12-27"},
        "unrelated-id": {"verifiedAt": "2026-12-22", "reviewThrough": "2026-12-28"},
    }
    write_programme_indexes(tmp_path, schools, programmes, guidance)
    compact = tmp_path / "programme-search.json"
    full = tmp_path / "programme-index.json"
    assert (
        len(gzip.compress(compact.read_bytes()))
        < len(gzip.compress(full.read_bytes())) * 0.65
    )
    script = """
        import {decodeProgrammeSearch,decodeProgrammeIndex} from './web/frontend-data.js';
        import {readFileSync} from 'node:fs';
        import assert from 'node:assert/strict';
        const load = i=>JSON.parse(readFileSync(process.argv[i],'utf8'));
        const data = load(1);
        const today = "2026-12-28";
        const rows = decodeProgrammeSearch(data,today);
        const expected = decodeProgrammeIndex(load(2),today);
        const byId = new Map(expected.map(p=>[p.id,p]));
        assert.equal(rows.length,expected.length);
        assert.equal(new Set(rows.map(p=>p.id)).size,expected.length);
        for(const row of rows) {
          const p=byId.get(row.id);
          for(const key of Object.keys(p)){
            if(['degreeType','faculty','sourceUrl','applicationUrl'].includes(key)
                && !row.sourceUrl) continue;
            assert.deepEqual(row[key],p[key],row.id+' '+key);
          }
        }
        const fixture=rows.find(p=>p.id==='example-accounting-and-finance-msc');
        assert(fixture.sourceUrl);
        assert.equal(fixture.guidance,null);
        assert(rows.find(p=>p.id==='unrelated-id').guidance);
        assert.throws(()=>decodeProgrammeSearch({...data,count:data.count+1},today));
    """
    subprocess.run(
        ["node", "--input-type=module", "-e", script, str(compact), str(full)],
        cwd=ROOT,
        check=True,
    )


def test_programme_index_round_trips_public_records_only():
    programmes = read_json(PROGRAMS_PATH)["programs"]
    payload = build_programme_index(programmes)
    assert (
        len(json.dumps(payload).encode()) < len(json.dumps(programmes).encode()) * 0.7
    )
    script = """
        import {decodeProgrammeIndex} from './web/frontend-data.js';
        import {readFileSync} from 'node:fs';
        console.log(JSON.stringify(decodeProgrammeIndex(JSON.parse(readFileSync(0,'utf8')))));
    """
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT,
        input=json.dumps(payload),
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    restored = json.loads(result.stdout)
    assert len(restored) == len(programmes)
    for item, original in zip(restored, programmes, strict=True):
        assert all(item[key] == value for key, value in original.items())


def test_frontend_decoder_restores_record_fields() -> None:
    node = shutil.which("node")
    assert node is not None, "Node.js is required for frontend payload tests"
    module_uri = (ROOT / "web" / "frontend-data.js").resolve().as_uri()
    script = f"""
      import {{ decodeRecordBundle }} from {json.dumps(module_uri)};
      const universities = [{{
        id: "test-university", school: "Test University", qsRank: 9,
        country: "Testland", region: "Europe"
      }}];
      const bundle = {{
        dictionaries: {{
          scopes: [["test-program", "programme", "Test MSc"]],
          intakes: [["Fall 2027", {{ cycleYear: 2027, term: "fall" }}]],
          rounds: ["Round 1"], categorySets: [["all"]],
          urls: ["https://apply.example", "https://source.example"],
          statuses: ["official"], sourceCycles: [], confidences: [],
          monitors: [{{ status: "ok" }}], deadlineSemantics: ["before"]
          , trustStatuses: ["needs-review"]
        }},
        rows: [["window-1", 0, 0, 0, 0, 0, "2026-09-01", "2026-12-01", 0, 1, "2026-08-14", null, 0, -1, -1, null, 0, 0, 0]]
      }};
      console.log(JSON.stringify(decodeRecordBundle(bundle, universities)[0]));
    """
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        check=True,
        capture_output=True,
        text=True,
    )
    record = json.loads(result.stdout)
    assert record["id"] == "window-1"
    assert record["universityId"] == "test-university"
    assert record["program"] == "Test MSc"
    assert record["applicationUrl"] == "https://apply.example"
    assert record["sourceUrl"] == "https://source.example"
    assert record["sourceMonitor"] == {"status": "ok"}
    assert record["deadlineSemantics"] == "before"
    assert record["trustStatus"] == "needs-review"
