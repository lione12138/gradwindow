from __future__ import annotations

import copy
import json

from gradwindow.catalogue_reviews import catalogue_reviews
from gradwindow.intakes import intake_identity
from gradwindow.paths import APPLICATIONS_PATH
from gradwindow.predictions import (
    generate_predictions,
    official_cycle_key,
    shift_date_one_year,
    shift_intake_one_year,
    window_signature,
)
from gradwindow.reviewed_deadlines import load_reviewed_deadlines
from gradwindow.window_reviews import window_reviews


def test_shift_helpers_handle_years_and_leap_days() -> None:
    assert shift_date_one_year("2024-02-29") == "2025-02-28"
    assert shift_intake_one_year("Michaelmas 2026") == "Michaelmas 2027"
    assert shift_intake_one_year("2026/2027 cycle") == "2027/2028 cycle"
    assert shift_intake_one_year("2026/27 cycle") == "2027/28 cycle"


def test_current_windows_generate_next_cycle_predictions(tmp_path) -> None:
    output = tmp_path / "predictions.json"
    payload = generate_predictions(output_path=output)
    applications = json.loads(APPLICATIONS_PATH.read_text(encoding="utf-8"))
    latest_by_signature = {}
    for item in applications["applications"]:
        signature = window_signature(item)
        current = latest_by_signature.get(signature)
        if current is None or (
            item["closesAt"],
            item["verifiedAt"],
            item["id"],
        ) > (
            current["closesAt"],
            current["verifiedAt"],
            current["id"],
        ):
            latest_by_signature[signature] = item
    official_keys = {official_cycle_key(item) for item in applications["applications"]}
    expected_sources = {
        item["id"]
        for signature, item in latest_by_signature.items()
        if (
            *signature,
            intake_identity(
                {
                    "intake": shift_intake_one_year(item["intake"]),
                }
            ),
        )
        not in official_keys
    }
    reviewed = {
        r.record_id
        for r in window_reviews(applications["applications"]).values()
        if r.action in {"hold", "no-prediction"}
    }
    replaced = {
        (r.programme_id, r.cycle_year)
        for r in catalogue_reviews().values()
        if r.kind == "replacement"
    }
    old_code = {
        item["id"]
        for item in applications["applications"]
        if (item["scopeId"], intake_identity(item)[0] + 1) in replaced
    }
    assert {
        "uq-cyber-security-master-5257-2026-semester-1",
        "uq-cyber-security-master-5257-2026-semester-2",
    } <= old_code
    from gradwindow.predictions import _overlaps_reviewed_round

    deadlines = {}
    for r in load_reviewed_deadlines()["deadlines"]:
        key = (
            r["universityId"],
            r["programmeId"],
            r["intake"].casefold(),
            tuple(sorted(r["applicantCategories"])),
        )
        deadlines.setdefault(key, []).append(r)
    superseded = {
        r["id"]
        for r in latest_by_signature.values()
        if r["scopeType"] == "programme"
        and any(
            _overlaps_reviewed_round(r, d)
            for d in deadlines.get(
                (
                    r["universityId"],
                    r["scopeId"],
                    shift_intake_one_year(r["intake"]).casefold(),
                    tuple(sorted(r["applicantCategories"])),
                ),
                [],
            )
        )
    }
    inferred = {
        r["id"]
        for r in latest_by_signature.values()
        if "configured cycle-default" in r.get("evidence", "")
    }
    assert inferred
    assert {
        item["basedOnRecordId"] for item in payload["predictions"]
    } == expected_sources - old_code - reviewed - superseded - inferred
    # The renamed main deadline supersedes the old projection for 2027.
    assert not any(
        item["basedOnRecordId"] == "cambridge-advanced-computer-science-michaelmas-2026"
        for item in payload["predictions"]
    )
    cambridge = next(
        item
        for item in payload["predictions"]
        if item["basedOnRecordId"]
        == "cambridge-advanced-computer-science-mphil-2027-main-deadline"
    )
    assert cambridge["intake"] == "Michaelmas 2028"
    assert cambridge["opensAt"] == "2027-09-09"
    assert cambridge["closesAt"] == "2028-02-25"
    assert cambridge["confidence"] == "low"
    assert cambridge["evidenceCycleCount"] == 2
    assert cambridge["methodology"] == "calendar-date-shift-plus-one-year"
    assert "not a forecast" in cambridge["disclaimer"]
    tsinghua = next(
        item
        for item in payload["predictions"]
        if item["basedOnRecordId"]
        == "tsinghua-advanced-computing-master-2027-second-application-round-international-students"
    )
    assert tsinghua["intake"] == "Autumn 2028"
    assert tsinghua["opensAt"] == "2028-01-01"
    assert tsinghua["closesAt"] == "2028-02-27"
    assert tsinghua["evidenceCycleCount"] == 2
    kth = next(
        item
        for item in payload["predictions"]
        if item["basedOnRecordId"] == "kth-computer-science-autumn-2027"
    )
    # KTH specifies August. The stable source ID still contains "autumn".
    assert kth["intake"] == "August 2028"
    assert kth["intakeDetails"]["startMonth"] == 8
    assert kth["opensAt"] == "2027-10-16"
    assert kth["closesAt"] == "2028-01-15"
    assert payload["meta"]["official"] is False


def test_deadline_only_supersedes_only_the_exact_programme_route(tmp_path):
    row = {
        "id": "past",
        "universityId": "university",
        "scopeType": "programme",
        "scopeId": "p",
        "round": "Round 1",
        "intake": "September 2026",
        "applicantCategories": ["all"],
        "sourceUrl": "https://example.edu/p",
        "applicationUrl": "https://example.edu/apply",
        "opensAt": "2025-10-10",
        "closesAt": "2025-12-30",
        "verifiedAt": "2025-11-24",
    }
    app = tmp_path / "applications.json"
    app.write_text(json.dumps({"applications": [row]}), encoding="utf-8")
    reviewed = {
        "universityId": "university",
        "programmeId": "p",
        "intake": "September 2027",
        "round": "Round 1",
        "applicantCategories": ["all"],
        "closesAt": "2026-12-31",
    }
    for edit in (
        {},
        {"programmeId": "q"},
        {"intake": "May 2027"},
        {"round": "Round 2"},
        {"applicantCategories": ["international-students"]},
        {"universityId": "another"},
    ):
        result = generate_predictions(
            tmp_path / "predictions.json",
            app,
            reviewed_deadlines=[{**reviewed, **edit}],
        )
        assert len(result["predictions"]) == int(bool(edit))

    for past, current, page, count in (
        ("Main application deadline", "Round 3", None, 0),
        ("Round 2", "Main deadline", None, 0),
        ("Round 3 (Clearing Round*)", "Round 3 (Clearing Round)", None, 0),
        ("Round 2 (Clearing)", "Full-time Round 2 (Clearing)", row["sourceUrl"], 0),
        (
            "Round 2 (Clearing)",
            "Full-time Round 2 (Clearing)",
            "https://example.edu/other",
            1,
        ),
        ("Round 1", "Round 2", row["sourceUrl"], 1),
    ):
        app.write_text(
            json.dumps({"applications": [dict(row, round=past)]}), encoding="utf-8"
        )
        result = generate_predictions(
            tmp_path / "predictions.json",
            app,
            reviewed_deadlines=[dict(reviewed, round=current, sourceUrl=page)],
        )
        assert len(result["predictions"]) == count


def test_official_target_cycle_replaces_the_matching_prediction(tmp_path) -> None:
    applications = json.loads(APPLICATIONS_PATH.read_text(encoding="utf-8"))
    source = next(
        item
        for item in applications["applications"]
        if item["id"] == "eth-autumn-2026-international-bachelors"
    )
    official = copy.deepcopy(source)
    official.update(
        {
            "id": "eth-autumn-2027-international-bachelors",
            "intake": "Fall 2027",
            "opensAt": "2026-11-02",
            "closesAt": "2026-11-30",
            "verifiedAt": "2026-08-01",
            "evidence": "Official target-cycle fixture.",
        }
    )
    applications["applications"].append(official)
    applications_path = tmp_path / "applications.json"
    applications_path.write_text(
        json.dumps(applications, ensure_ascii=False),
        encoding="utf-8",
    )

    payload = generate_predictions(
        output_path=tmp_path / "predictions.json",
        applications_path=applications_path,
    )
    matching_2027 = [
        item
        for item in payload["predictions"]
        if item["universityId"] == source["universityId"]
        and item["scopeType"] == source["scopeType"]
        and item["scopeId"] == source["scopeId"]
        and item["round"] == source["round"]
        and item["intake"] == "Autumn 2027"
    ]
    assert matching_2027 == []
    assert any(
        item["basedOnRecordId"] == official["id"] and item["intake"] == "Fall 2028"
        for item in payload["predictions"]
    )


def test_official_target_cycle_is_not_predicted_when_prior_deadline_is_later(
    tmp_path,
) -> None:
    applications = json.loads(APPLICATIONS_PATH.read_text(encoding="utf-8"))
    source = copy.deepcopy(applications["applications"][0])
    source.update(
        {
            "id": "canonical-key-fall-2026",
            "intake": "Fall 2026",
            "intakeDetails": {
                "label": "Fall 2026",
                "cycleYear": 2026,
                "academicYearEnd": None,
                "term": "fall",
                "startMonth": 9,
            },
            "opensAt": "2025-09-01",
            "closesAt": "2027-01-15",
            "verifiedAt": "2026-08-01",
        }
    )
    official = copy.deepcopy(source)
    official.update(
        {
            "id": "canonical-key-fall-2027",
            "intake": "Fall 2027",
            "intakeDetails": {
                "label": "Fall 2027",
                "cycleYear": 2027,
                "academicYearEnd": None,
                "term": "fall",
                "startMonth": 9,
            },
            "opensAt": "2026-09-01",
            "closesAt": "2026-12-01",
            "verifiedAt": "2026-08-02",
        }
    )
    applications["applications"] = [source, official]
    applications_path = tmp_path / "applications.json"
    applications_path.write_text(json.dumps(applications), encoding="utf-8")

    payload = generate_predictions(
        output_path=tmp_path / "predictions.json",
        applications_path=applications_path,
    )

    assert not any(item["intake"] == "Fall 2027" for item in payload["predictions"])


def test_repeated_historical_cycles_raise_prediction_confidence(tmp_path) -> None:
    applications = json.loads(APPLICATIONS_PATH.read_text(encoding="utf-8"))
    source = next(
        item
        for item in applications["applications"]
        if item["id"] == "cambridge-advanced-computer-science-michaelmas-2026"
    )
    # Isolate the two historical observations from live review exclusions.
    source["id"] = "test-repeated-cycle-2026"
    previous = copy.deepcopy(source)
    previous.update(
        {
            "id": "test-repeated-cycle-2025",
            "intake": "Michaelmas 2025",
            "opensAt": "2024-09-03",
            "closesAt": "2025-02-26",
            "verifiedAt": "2025-06-14",
        }
    )
    applications["applications"] = [source, previous]
    applications_path = tmp_path / "applications.json"
    applications_path.write_text(json.dumps(applications), encoding="utf-8")

    payload = generate_predictions(
        output_path=tmp_path / "predictions.json",
        applications_path=applications_path,
    )
    prediction = next(
        item
        for item in payload["predictions"]
        if item["basedOnRecordId"] == source["id"]
    )
    assert prediction["confidence"] == "medium"
    assert prediction["evidenceCycleCount"] == 2
