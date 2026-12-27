from gradwindow.frontend import _japan_schedule, _official_cutoff
from gradwindow.io import read_json
from gradwindow.paths import APPLICATIONS_PATH
from gradwindow.verified_sources import load_checks


def test_reviewed_cutoffs_require_the_exact_intake_round_and_deadline():
    rows = read_json(APPLICATIONS_PATH)["applications"]
    checks = load_checks()
    examples = {
        "ntu-computer-science-information-engineering-master-2027-international-round-2": "16:00+08:00",
        "utokyo-graduate-school-of-engineering-chemical-system-engineering-master-2027-ime-january": "15:00+09:00",
        "nagoya-g30-automotive-engineering-engineering-master-2027": "12:00+09:00",
    }
    by_id = {r["id"]: r for r in rows}
    for key, expected in examples.items():
        raw = by_id[key]
        excerpt = _japan_schedule(raw, checks.get(key, {}))
        row = raw | {"dataStatus": "official", "_reviewedSchedule": excerpt}
        assert _official_cutoff(row) == expected
        for change in (
            {"sourceUrl": "https://example.org"},
            {"trustStatus": "stale"},
            {"dataStatus": "predicted"},
            {"round": "Other round"},
            {"intake": "October 2031"},
            {"applicantCategories": ["all"]},
            {"opensAt": "2026-01-01"},
            {"closesAt": "2027-02-10"},
            {"evidence": ""},
            {"deadlineSemantics": "before"},
        ):
            assert _official_cutoff(row | change) is None
        if excerpt:
            assert _official_cutoff(row | {"_reviewedSchedule": ""}) is None
            assert not _japan_schedule(raw | {"scopeId": "other"}, checks[key])
            assert not _japan_schedule(raw | {"closesAt": "2027-02-10"}, checks[key])
