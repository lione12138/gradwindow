from datetime import date

import pytest

from gradwindow.frontend import _official_cutoff
from gradwindow.io import read_json, write_json
from gradwindow.paths import APPLICATIONS_PATH
from gradwindow.reviewed_observations import (
    JOINT_ADMISSIONS,
    REVIEWED_INTAKES,
    joint_proof,
    joint_source,
)
from gradwindow.scoped_cutoffs import scoped_schedule
from gradwindow.verified_sources import _bound, _other_periods, load_checks
from gradwindow.window_reviews import observation_fingerprint, window_reviews


@pytest.fixture(scope="module")
def records():
    return {
        row["id"]: row for row in read_json(APPLICATIONS_PATH)["applications"]
    }, load_checks()


@pytest.mark.parametrize("key", sorted(REVIEWED_INTAKES))
def test_different_intake_requires_the_exact_catalogue_and_schedule(records, key):
    rows, checks = records
    row, proof = rows[key], checks[key]
    catalog = proof["reviewedCatalogueRows"]
    program = {"parseStatus": REVIEWED_INTAKES[key].status, "windowCount": len(catalog)}
    matched = list(catalog.items())
    assert _other_periods(row, program, matched, proof)
    assert not _other_periods(dict(row, intake="Fall 2029"), program, matched, proof)
    assert not _other_periods(row, program, matched, dict(proof, evidence=[]))
    assert not _other_periods(row, dict(program, windowCount=2), matched, proof)
    other = {k: dict(v, closesAt="2027-04-30") for k, v in matched}
    assert not _other_periods(
        row, program, list(other.items()), dict(proof, reviewedCatalogueRows=other)
    )


@pytest.mark.parametrize("key", sorted(JOINT_ADMISSIONS))
def test_partner_source_is_scoped_to_one_approved_observation(records, key, tmp_path):
    rows, checks = records
    row, proof = rows[key], checks[key]
    today = date.fromisoformat(proof["checkedAt"][:10])
    assert _bound(row, proof, today) and joint_proof(proof)
    assert joint_source(
        key, row["universityId"], row["sourceUrl"], observation_fingerprint(row)
    )
    assert key in window_reviews([row])
    different = dict(row, applicantCategories=["unrelated"])
    assert not joint_source(
        key, row["universityId"], row["sourceUrl"], observation_fingerprint(different)
    )
    for field in ("programmeId", "sourceUrl", "method"):
        assert not joint_proof(dict(proof, **{field: "other"}))
    for change in [
        {"evidence": proof["evidence"][:-1]},
        {
            "observations": proof["observations"]
            | {"another": observation_fingerprint(row)}
        },
        {"sourceUrl": proof["sourceUrl"] + "?another"},
        {"observations": {key: observation_fingerprint(different)}},
    ]:
        path = tmp_path / "checks.json"
        write_json(path, {"checks": [proof | change]})
        with pytest.raises(ValueError, match="Untrusted"):
            load_checks(path)


@pytest.mark.parametrize(
    ("key", "clock"),
    [
        ("yonsei-sinchon-campus-education-master-fall-2027-general", "17:00+09:00"),
        (
            "mit-data-economics-and-design-of-policy-masters-spring-2028-all",
            "23:59-05:00",
        ),
        (
            "geneva-international-dispute-settlement-mids-llm-2027-28-round-2",
            "23:59+01:00",
        ),
        (
            "uzh-comparative-and-international-studies-macis-master-autumn-2027-second-application-period",
            "11:59+02:00",
        ),
        (
            "ukm-nycu-microengineering-and-nanoelectronics-msc-fall-2027-dual-degree",
            "11:59+08:00",
        ),
        (
            "unc-education-school-administration-msa-2027-final-application-deadline",
            "23:59-05:00",
        ),
    ],
)
def test_partner_and_programme_cutoffs_require_the_complete_review(records, key, clock):
    rows, checks = records
    row, proof = rows[key], checks[key]
    excerpt = scoped_schedule(row, proof)
    display = row | {
        "dataStatus": "official",
        "trustStatus": "current",
        "_reviewedSchedule": excerpt,
    }
    assert _official_cutoff(display) == clock
    for change in [
        {"trustStatus": "stale"},
        {"dataStatus": "predicted"},
        {"deadlineSemantics": "before"},
        {"closesAt": "2027-12-01"},
        {"applicantCategories": ["unrelated"]},
        {"sourceUrl": "https://example.org/other"},
        {"_reviewedSchedule": ""},
    ]:
        assert _official_cutoff(display | change) is None
    assert not scoped_schedule(row, dict(proof, evidence=proof["evidence"][:-1]))
    assert not scoped_schedule(row, dict(proof, reviewedBy=""))
