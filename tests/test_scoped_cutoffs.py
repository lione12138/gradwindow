from gradwindow.io import read_json
from gradwindow.paths import APPLICATIONS_PATH
from gradwindow.reviewed_deadlines import REVIEWED_DEADLINES_PATH
from gradwindow.scoped_cutoffs import scoped_cutoff, scoped_schedule
from gradwindow.verified_sources import load_checks


def _check_binding(row, expected, scope):
    assert scoped_cutoff(row) == expected
    for change in (
        {scope: "other"},
        {"universityId": "other"},
        {"sourceUrl": "https://example.org/"},
        {"intake": "Autumn 2028"},
        {"round": "Other round"},
        {"applicantCategories": ["other"]},
        {"opensAt": "2026-02-01"},
        {"closesAt": "2027-02-20"},
        {"dataStatus": "predicted"},
        {"trustStatus": "stale"},
        {"deadlineSemantics": "before"},
        {"evidence": None},
    ):
        assert scoped_cutoff(row | change) is None


def test_schedule_fingerprint_and_exact_round_required():
    checks = load_checks()
    records = {row["id"]: row for row in read_json(APPLICATIONS_PATH)["applications"]}
    prefix = "aalto-sustainable-urban-mobility-transitions-eit-msc-2027-round-"
    for key, expected in (
        ("kyoto-environmental-management-general-master-2027-general", "15:00+09:00"),
        (prefix + "1", "13:00+02:00"),
        (prefix + "2", "15:00+03:00"),
        (
            "iitd-abu-dhabi-energy-transition-sustainability-mtech-semester-i-2027-28-all",
            "17:00+04:00",
        ),
    ):
        raw, proof = records[key], checks[key]
        excerpt = scoped_schedule(raw, proof)
        row = raw | {"dataStatus": "official", "_reviewedSchedule": excerpt}
        _check_binding(row, expected, "scopeId")
        assert not scoped_schedule(raw | {"evidence": "changed"}, proof)
        assert not scoped_schedule(raw, proof | {"evidence": proof["evidence"] * 2})
        assert not scoped_schedule(raw, proof | {"evidence": proof["evidence"][:-1]})
        assert not scoped_schedule(raw, proof | {"observations": {}})
        assert not scoped_schedule(raw, proof | {"reviewedBy": ""})
        assert not scoped_schedule(raw, proof | {"sourceUrl": "https://example.org/"})
        assert scoped_cutoff(row | {"_reviewedSchedule": ""}) is None
        if key.startswith(prefix):
            other = next(
                x["excerpt"] for x in proof["evidence"] if x["excerpt"] != excerpt
            )
            assert scoped_cutoff(row | {"_reviewedSchedule": other}) is None


def test_deadline_only_requires_review_and_unambiguous_primary_text():
    rows = read_json(REVIEWED_DEADLINES_PATH)["deadlines"]
    deadlines = {row["id"]: row for row in rows}
    for key, expected in (
        ("iitd-abu-dhabi-mtech-2027-round-1", "17:00+04:00"),
        ("iitd-abu-dhabi-mtech-2027-round-2", "17:00+04:00"),
        (
            "uzh-quantitative-finance-specialized-master-master-2027-preselection-reviewed-deadline",
            "23:59+01:00",
        ),
    ):
        row = deadlines[key]
        _check_binding(row, expected, "programmeId")
        assert scoped_cutoff(row | {"reviewedBy": ""}) is None
        proof = row["evidence"]
        assert scoped_cutoff(row | {"evidence": proof * 2}) is None
        text = proof[0]["excerpt"].replace("2027", "2028")
        changed = [proof[0] | {"excerpt": text}, *proof[1:]]
        assert scoped_cutoff(row | {"evidence": changed}) is None


def test_department_and_portal_disagree_on_mba_clock():
    from gradwindow.frontend import _reviewed_cutoff

    rows = read_json(REVIEWED_DEADLINES_PATH)["deadlines"]
    mba = [
        r
        for r in rows
        if r["applicantCategories"] == ["iitd-cat-2026"]
        and r["closesAt"] == "2027-01-25"
    ]
    assert len(mba) == 2
    for row in mba:
        assert _reviewed_cutoff(row) is None
        assert (
            "11:59" in row["restriction"]["zh"] and "23:59" in row["restriction"]["zh"]
        )
