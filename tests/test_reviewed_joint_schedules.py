from copy import deepcopy
from datetime import date

import pytest

from gradwindow.io import read_json, write_json
from gradwindow.opening_watches import check_reviewed_passages
from gradwindow.paths import APPLICATIONS_PATH
from gradwindow.verified_sources import joint_schedule, load_checks, uq_domestic_summer


@pytest.fixture(scope="module")
def reviewed():
    checks = load_checks()
    return [
        (row, checks[row["id"]])
        for row in read_json(APPLICATIONS_PATH)["applications"]
        if row["id"] in checks
    ]


def test_joint_schedule_url_is_bound_to_one_school_programme_and_primary(
    reviewed, tmp_path
):
    schedules = [
        (row, proof, part)
        for row, proof in reviewed
        for part in proof.get("evidence", [])
        if joint_schedule(proof, part)
    ]
    assert {row["universityId"] for row, _, _ in schedules} >= {
        "university-complutense-madrid",
        "university-of-exeter",
        "wageningen-university-and-research",
    }
    for row, proof, part in schedules:
        day = date.fromisoformat(proof["checkedAt"][:10])
        result = check_reviewed_passages(
            [],
            [],
            day,
            lambda url, excerpt=part["excerpt"]: f"<p>{excerpt}</p>",
            schedules=[(row, proof)],
        )
        assert any(
            item["sourceUrl"] == part["sourceUrl"] and item["status"] == "matched"
            for item in result
        )
        assert not joint_schedule(dict(proof, evidence=[part]), part)
        for key in ("universityId", "programmeId", "sourceUrl", "method"):
            assert not joint_schedule(dict(proof, **{key: "other"}), part)
        for replacement in (
            dict(part, watchExcerpt=False),
            dict(part, sourceUrl=part["sourceUrl"] + "other"),
        ):
            bad = deepcopy(proof)
            bad["evidence"][proof["evidence"].index(part)] = replacement
            path = tmp_path / "checks.json"
            write_json(path, {"checks": [bad]})
            with pytest.raises(ValueError, match="Untrusted"):
                load_checks(path)
        result = check_reviewed_passages(
            [], [], day, lambda url: "new schedule", schedules=[(row, proof)]
        )
        assert any(
            item["sourceUrl"] == part["sourceUrl"] and item["status"] == "changed"
            for item in result
        )


def test_uq_domestic_summer_requires_matching_course_year_and_domestic_tab(reviewed):
    records = [(r, p) for r, p in reviewed if uq_domestic_summer(r, p)]
    assert {row["scopeId"] for row, _ in records} == {
        "uq-speech-pathology-studies-master-5228",
        "uq-physiotherapy-studies-master-5267",
    }
    for row, proof in records:
        assert row["intakeDetails"]["startMonth"] == 11
        for field, value in [
            ("applicantCategories", ["international-students"]),
            ("intake", "Summer Semester 2027"),
            ("opensAt", "2027-09-01"),
            ("closesAt", "2027-09-01"),
            ("sourceUrl", row["sourceUrl"].replace("2027", "2028")),
        ]:
            assert not uq_domestic_summer(dict(row, **{field: value}), proof)
        different = deepcopy(proof)
        evidence = different["evidence"][0]
        evidence["excerpt"] = evidence["excerpt"].replace("domestic", "international")
        assert not uq_domestic_summer(row, different)
