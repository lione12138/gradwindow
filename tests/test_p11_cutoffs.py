from datetime import date, datetime, timedelta, timezone

from gradwindow.frontend import _compact_records, _in_initial_bundle, _official_cutoff
from gradwindow.io import read_json
from gradwindow.paths import APPLICATIONS_PATH
from gradwindow.scoped_cutoffs import scoped_schedule
from gradwindow.verified_sources import load_checks

_KCL = (
    "kcl-adult-nursing-registration-msc-september-2027-all",
    "kcl-mental-health-nursing-registration-msc-september-2027-all",
    "kcl-dual-nursing-registration-mnurs-september-2027-all",
)
_UNC = "unc-education-school-counseling-m-e-2027-application-deadline"


def _observations():
    checks = load_checks()
    records = {r["id"]: r for r in read_json(APPLICATIONS_PATH)["applications"]}
    for key in (*_KCL, _UNC):
        raw, proof = records[key], checks[key]
        row = raw | {
            "dataStatus": "official",
            "trustStatus": "current",
            "_reviewedSchedule": scoped_schedule(raw, proof),
            "program": proof["title"],
        }
        yield raw, proof, row


def test_exact_uk_and_eastern_clocks_reach_compact_board():
    for raw, _, row in _observations():
        unc = raw["id"] == _UNC
        expected = "23:59-05:00" if unc else "18:00+00:00"
        assert _official_cutoff(row) == expected
        compact = _compact_records([row], {row["universityId"]: 0})
        assert compact["rows"][0][19] == expected
        instant = datetime.fromisoformat(f"{row['closesAt']}T{expected}")
        beijing = instant.astimezone(timezone(timedelta(hours=8)))
        assert beijing.strftime("%Y-%m-%d %H:%M") == (
            "2027-01-13 12:59" if unc else "2027-01-14 02:00"
        )
        day = date.fromisoformat(row["closesAt"])
        assert _in_initial_bundle(row, day)
        assert _in_initial_bundle(row, day + timedelta(days=1)) is unc
        assert not _in_initial_bundle(row, day + timedelta(days=2))


def test_programme_clocks_require_reviewed_evidence_and_scope():
    for raw, proof, row in _observations():
        assert not scoped_schedule(raw | {"evidence": "changed"}, proof)
        for change in (
            {"method": "official-course-panel"},
            {"reviewedBy": ""},
            {"programmeId": "other"},
            {"sourceUrl": "https://example.org/"},
            {"observations": {}},
            {"evidence": proof["evidence"][:-1]},
        ):
            assert not scoped_schedule(raw, proof | change)
        for index, part in enumerate(proof["evidence"]):
            changed = list(proof["evidence"])
            changed[index] = part | {"excerpt": part["excerpt"] + " (updated)"}
            assert not scoped_schedule(raw, proof | {"evidence": changed})
        for change in (
            {"id": "other"},
            {"scopeId": "other"},
            {"scopeType": "programme-group"},
            {"applicantCategories": ["international-students"]},
            {"sourceUrl": "https://example.org/"},
            {"applicationUrl": "https://example.org/"},
            {"intake": "September 2028"},
            {"round": "Priority financial support"},
            {"opensAt": "2026-08-01"},
            {"closesAt": "2026-10-15"},
            {"deadlineSemantics": "before"},
            {"trustStatus": "needs-review"},
            {"dataStatus": "predicted"},
            {"evidence": ""},
            {"_reviewedSchedule": ""},
        ):
            assert _official_cutoff(row | change) is None
