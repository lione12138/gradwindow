import json

import pytest

from gradwindow.programme_adapters.georgia_tech import (
    APPLICATION_URL,
    CATALOG_URL,
    MANAGEMENT_URL,
    GeorgiaTechAdapter,
)

PROGRAMME = {
    "guid": "176f261a-c9b1-c5bf-0b10-50839cf65a7d",
    "name": "Major in Management",
    "campus": "Atlanta",
    "level": "Masters",
    "unit": "Management",
    "unit_college": "Scheller (Business)",
    "terms": [
        {"ayt_guid": "fall", "name": "Fall 2027"},
        {"ayt_guid": "old", "name": "Fall 2026"},
    ],
    "deadlines": [
        {"ayt_guid": "fall", "date": "06/15/2027"},
        {"ayt_guid": "old", "date": "06/16/2026"},
    ],
}

PAGE = """
<h2>M.S. Major in Management Admissions</h2>
<section>
<h2>Fall 2027 Admissions</h2>
<p>Applications for Fall 2027 open August 17, 2026.
Any applications submitted after May 14, 2027 will be reviewed on a rolling basis.
International applicants are encouraged to apply by Round 2.</p>
<table><thead><tr>
<th>Round</th><th>Application Deadline</th><th>Decision Notification</th><th>Enrollment Deadline</th>
</tr></thead><tbody>
<tr><td>1</td><td>October 20, 2026</td><td>December 4, 2026</td><td>January 15, 2027</td></tr>
<tr><td>2</td><td>January 8, 2027</td><td>February 26, 2027</td><td>March 19, 2027</td></tr>
<tr><td>3</td><td>March 10, 2027</td><td>April 23, 2027</td><td>May 20, 2027</td></tr>
<tr><td>4</td><td>May 14, 2027</td><td>Rolling</td><td>One Week After Notification</td></tr>
</tbody></table>
<p><a href="https://gradapp.gatech.edu/portal/program-info?cmd=view-program&amp;program=176f261a-c9b1-c5bf-0b10-50839cf65a7d">Start Your Application</a></p>
</section>
"""


def parse(page, rows):
    adapter = GeorgiaTechAdapter()
    adapter.minimum_expected_programmes = 1
    responses = {
        CATALOG_URL: json.dumps({"row": rows}),
        APPLICATION_URL: "Central admissions",
    }
    if page:
        responses[MANAGEMENT_URL] = page
    return adapter.parse_catalog_from_fetcher(responses.__getitem__).programmes


def test_scheller_rounds_use_shared_opening_and_only_application_column():
    other = {
        **PROGRAMME,
        "name": "Quantitative & Computational Finance (Management)",
        "guid": "finance",
    }
    target, finance = parse(PAGE, [PROGRAMME, other])
    rounds = [w for w in target.windows if w.intake == "Fall 2027"]
    assert [(w.round, w.closes_at) for w in rounds] == [
        ("Round 1", "2026-10-20"),
        ("Round 2", "2027-01-08"),
        ("Round 3", "2027-03-10"),
        ("Round 4", "2027-05-14"),
    ]
    assert all(
        w.opens_at == "2026-08-17"
        and w.opens_at_basis == "official"
        and w.applicant_categories == ["all"]
        and w.source_url == MANAGEMENT_URL
        for w in rounds
    )
    assert "rolling" in target.deadline_text
    assert "encouraged" in target.deadline_text
    assert [
        (w.intake, w.opens_at) for w in target.windows if w.intake != "Fall 2027"
    ] == [("Fall 2026", None)]
    assert all(w.opens_at is None for w in finance.windows)


def test_scheller_fetch_failure_defers_only_management():
    adapter = GeorgiaTechAdapter()
    adapter.minimum_expected_programmes = 1
    other = {**PROGRAMME, "name": "Finance", "guid": "other"}
    catalog = adapter.parse_catalog_from_fetcher(
        {
            CATALOG_URL: json.dumps({"row": [PROGRAMME, other]}),
            APPLICATION_URL: "Central admissions",
        }.__getitem__
    )
    assert len(catalog.programmes) == 2
    assert catalog.warnings[0]["sourceUrl"] == MANAGEMENT_URL
    assert catalog.diagnostics["detailFailedProgrammeIds"] == [
        "gatech-major-in-management-atlanta-master"
    ]


def test_scheller_does_not_fetch_or_apply_stages_to_online_or_bsms():
    online = {
        **PROGRAMME,
        "name": "Major in Management - Online",
        "campus": "Graduate Certificate Online",
    }
    bsms = {**PROGRAMME, "level": "BS/MS"}
    (programme,) = parse(None, [online, bsms])
    assert all(w.opens_at is None for w in programme.windows)


@pytest.mark.parametrize(
    "old,new",
    [
        ("Applications for Fall 2027", "Applications for Fall 2026"),
        ("Fall 2027 Admissions", "Fall 2028 Admissions"),
        ("August 17, 2026", "August 2026"),
        ("January 8, 2027", "January 8, 2026"),
        ("January 8, 2027", "TBA"),
        ("Application Deadline", "Deposit Deadline"),
        ("after May 14", "after May 20"),
        ("are encouraged", "are required"),
        ("176f261a", "other"),
        ("<td>3</td>", "<td>2</td>"),
        ("</tbody>", "<tr><td>5</td><td>June 15, 2027</td></tr></tbody>"),
    ],
)
def test_uncertain_or_conflicting_scheller_schedule_stays_incomplete(old, new):
    (programme,) = parse(PAGE.replace(old, new), [PROGRAMME])
    assert all(w.opens_at is None for w in programme.windows)
