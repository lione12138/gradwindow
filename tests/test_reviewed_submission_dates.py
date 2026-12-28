from gradwindow.frontend import _reviewed_cutoff
from gradwindow.reviewed_deadlines import (
    load_reviewed_deadlines,
    validate_reviewed_deadlines,
)
from gradwindow.reviewed_observations import reviewed_partner_deadline
from gradwindow.schedule_dates import schedule_dates_match


def test_late_round_requires_an_explicit_same_year_submission_range():
    text = "Late applications will be accepted between 15 April and 15 June 2027."
    dates = ["2027-04-15", "2027-06-15"]
    assert schedule_dates_match(text, dates)
    assert not schedule_dates_match(text, ["2026-04-15", dates[1]])
    assert not schedule_dates_match(text, ["2027-04-14", dates[1]])
    assert not schedule_dates_match(text.replace("15 June", "15 July"), dates)
    assert not schedule_dates_match(
        text.replace("Late applications", "Interviews"), dates
    )


def test_msms_submission_clock_belongs_to_the_partner_round_only():
    url = "https://mitsloan.mit.edu/msms/master-science-management-studies/admissions"
    phrase = (
        "Deadline Decision date February 18, 2027 April 2027 "
        "All applications should be received by 3:00 pm EST on the deadline date."
    )
    row = {
        "universityId": "massachusetts-institute-of-technology-mit",
        "programmeId": "mit-sloan-master-of-science-in-management-studies-masters",
        "sourceUrl": url,
        "opensAt": None,
        "intake": "2027",
        "round": "Application deadline",
        "applicantCategories": ["mit-sloan-msms-partner"],
        "closesAt": "2027-02-18",
        "dataStatus": "deadline-only",
        "reviewedBy": "reviewer",
        "evidence": [
            {"sourceUrl": url, "excerpt": phrase},
            {
                "sourceUrl": "https://mit.edu/program.pdf",
                "excerpt": "February 18, 2027",
            },
        ],
    }
    assert _reviewed_cutoff(row) == "15:00-05:00"
    for change in [
        {"applicantCategories": ["all"]},
        {"closesAt": "2027-02-19"},
        {"programmeId": "other"},
        {"intake": "2028"},
        {"round": "Early deadline"},
        {"reviewedBy": None},
        {"deadlineSemantics": "before"},
        {"evidence": [{"sourceUrl": url, "excerpt": phrase.replace("EST", "EDT")}]},
        {"evidence": [{"sourceUrl": url, "excerpt": phrase + " February 18, 2027"}]},
    ]:
        assert _reviewed_cutoff(row | change) is None


def test_partner_evidence_is_scoped_to_reviewed_records():
    rows = [
        r
        for r in load_reviewed_deadlines()["deadlines"]
        if reviewed_partner_deadline(r)
    ]
    assert {r["universityId"] for r in rows} >= {
        "korea-university",
        "wageningen-university-and-research",
    }
    for row in rows:
        for change in [
            {"applicantCategories": ["all"]},
            {"programmeId": "other"},
            {"applicationUrl": "https://example.edu/"},
            {"intake": "September 2028"},
            {"sourceUrl": row["sourceUrl"] + "#alternative"},
            {"evidence": row["evidence"][:-1]},
            {"restriction": None},
        ]:
            assert not reviewed_partner_deadline(row | change)

    row = next(r for r in rows if r["universityId"] == "korea-university")

    def validate(record):
        return validate_reviewed_deadlines(
            {"deadlines": [record]},
            [{"id": "korea-university", "officialDomains": ["korea.ac.kr"]}],
            [{"id": row["programmeId"], "universityId": "korea-university"}],
            [{"id": row["applicantCategories"][0]}, {"id": "all"}],
        )

    assert not validate(row)
    assert any(
        "official university domains" in e
        for e in validate(row | {"applicantCategories": ["all"]})
    )
