import json
from datetime import date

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


def test_scheller_online_masters_keeps_its_key_without_certificate_campus_label():
    record = {
        **PROGRAMME,
        "guid": "43e2fb9b-c445-b552-dfe6-3c7d2a5594e5",
        "name": "Major in Management - Online",
        "campus": "Graduate Certificate Online",
    }
    (programme,) = parse(None, [record, {**record, "level": "Graduate Certificate"}])
    assert programme.name == "Major in Management - Online"
    assert (
        programme.id
        == "gatech-major-in-management-online-graduate-certificate-online-master"
    )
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


def _mba_page(evening=False):
    programme = {
        **PROGRAMME,
        "guid": "mba",
        "name": "Business Administration (Evening MBA)"
        if evening
        else "Business Administration (Full-time MBA)",
        "campus": "MBA Evening" if evening else "Atlanta",
        "deadlines": [
            {"ayt_guid": "fall", "date": "06/16/2027" if evening else "05/05/2027"}
        ],
    }
    dates = (
        ["January 30, 2027", "March 5, 2027", "April 30, 2027", "June 15, 2027"]
        if evening
        else ["October 5, 2026", "January 8, 2027", "March 5, 2027", "April 30, 2027"]
    )
    rows = "".join(
        f"<tr><td>{i}</td><td>{day}</td><td>Invitation</td><td>Rolling</td><td>Later</td></tr>"
        for i, day in enumerate(dates, 1)
    )
    html = f"""
    <h1>{"Evening" if evening else "Full-time"} MBA Admissions</h1>
    <p>No, we do not issue F-1 or J-1 visas for Evening MBA students.</p>
    <h3>Fall 2027 {"Evening" if evening else "Start"} MBA Application Deadlines</h3>
    <table><caption>Fall 2027 {"Application" if evening else "MBA Application"} Deadline Dates</caption>
    <tr><th>Round</th><th>Application Deadline</th><th>Interviews</th>
    <th>Decision Notification</th><th>{"Enrollment Fee Due" if evening else "Deposit Deadline"}</th></tr>
    {rows}</table>
    <a href="https://gradapp.gatech.edu/portal/program-info?cmd=view-program&amp;program=mba">Start Your Application</a>
    """
    return programme, html


def _mba_catalog(programme, html):
    adapter = GeorgiaTechAdapter()
    adapter.minimum_expected_programmes = 1
    return adapter.parse_catalog_from_fetcher(
        lambda url: json.dumps({"row": [programme]}) if url == CATALOG_URL else html,
        today=date(2026, 12, 24),
    )


SPRING_TABLE = """
<h3>Spring 2028 Evening MBA Application Deadlines</h3>
<table><caption>Spring 2028 Evening MBA Application Deadlines</caption>
<tr><th>Round</th><th>Application Deadline</th><th>Interviews</th>
<th>Decision Notification</th><th>Enrollment Fee Due</th></tr>
<tr><td>1</td><td>August 25, 2027</td><td>Invitation</td><td>Later</td><td>Later</td></tr>
<tr><td>2</td><td>October 15, 2027</td><td>Invitation</td><td>Later</td><td>Later</td></tr>
</table>"""


@pytest.mark.parametrize(
    "table",
    [
        "",
        SPRING_TABLE.replace("Spring 2028", "Spring 2027"),
        SPRING_TABLE.replace("October 15", "October 14"),
        SPRING_TABLE.replace("August 25, 2027", "August 25, 2026"),
        SPRING_TABLE.replace("<caption>Spring 2028", "<caption>Spring 2027"),
        SPRING_TABLE.replace("Application Deadline</th>", "Decision Notification</th>"),
        SPRING_TABLE,
    ],
)
def test_evening_spring_requires_its_own_schedule_and_retains_visa_scope(table):
    record, html = _mba_page(True)
    record["terms"] = record["terms"] + [
        {"ayt_guid": "spring", "name": "Spring 2028"},
        {"ayt_guid": "past", "name": "Spring 2027"},
    ]
    record["deadlines"] += [
        {"ayt_guid": "spring", "date": "10/15/2027"},
        {"ayt_guid": "past", "date": "10/16/2026"},
    ]
    catalog = _mba_catalog(record, html + table)
    assert not catalog.warnings
    (programme,) = catalog.programmes
    assert len([w for w in programme.windows if w.intake == "Fall 2027"]) == 4
    (past,) = [w for w in programme.windows if w.intake == "Spring 2027"]
    assert past.applicant_categories == ["all"]
    assert past.closes_at == "2026-10-16"
    current = [w for w in programme.windows if w.intake == "Spring 2028"]
    assert all(
        not w.opens_at and w.applicant_categories == ["no-f1-j1-sponsorship-required"]
        for w in current
    )
    if table == SPRING_TABLE:
        assert [(w.round, w.closes_at) for w in current] == [
            ("Round 1", "2027-08-25"),
            ("Round 2", "2027-10-15"),
        ]
        assert all("scheller.gatech.edu" in w.source_url for w in current)
    else:
        (portal,) = current
        assert portal.round == "Application deadline"
        assert portal.closes_at == "2027-10-15"
        assert portal.source_url == programme.source_url


def test_unmatched_evening_spring_does_not_depend_on_a_live_fall_round():
    record, html = _mba_page(True)
    record["terms"] = [{"ayt_guid": "spring", "name": "Spring 2028"}]
    record["deadlines"] = [{"ayt_guid": "spring", "date": "10/15/2027"}]
    catalog = _mba_catalog(record, html)
    assert not catalog.warnings
    (programme,) = catalog.programmes
    (portal,) = programme.windows
    assert portal.applicant_categories == ["no-f1-j1-sponsorship-required"]
    assert portal.round == "Application deadline"
    assert portal.source_url == programme.source_url
    assert portal.closes_at == "2027-10-15"
    assert "do not issue F-1 or J-1" in programme.deadline_text
    missing = _mba_catalog(record, html.replace("do not issue", "issue"))
    assert missing.diagnostics["detailFailedProgrammeIds"] == [programme.id]


@pytest.mark.parametrize("evening", [False, True])
def test_mba_uses_only_numbered_submission_deadlines_for_the_linked_route(evening):
    programme, html = _mba_page(evening)
    result = _mba_catalog(programme, html).programmes[0]
    assert [w.round for w in result.windows] == [
        "Round 1",
        "Round 2",
        "Round 3",
        "Round 4",
    ]
    assert result.windows[-1].closes_at == ("2027-06-15" if evening else "2027-04-30")
    assert result.windows[-1].applicant_categories == (
        ["no-f1-j1-sponsorship-required"] if evening else ["all"]
    )
    if evening:
        missing = _mba_catalog(programme, html.replace("do not issue", "issue"))
        assert missing.diagnostics["detailFailedProgrammeIds"] == [result.id]
    assert all(
        w.intake == "Fall 2027"
        and w.opens_at is None
        and "scheller.gatech.edu" in w.source_url
        for w in result.windows
    )


@pytest.mark.parametrize(
    "old,new",
    [
        ("program=mba", "program=elsewhere"),
        ("Fall 2027 MBA", "Fall 2026 MBA"),
        ("<th>Application Deadline", "<th>Decision Deadline"),
        ("October 5, 2026", "October 2026"),
        ("April 30, 2027", "June 30, 2027"),
        ("<td>2</td>", "<td>1</td>"),
        ("March 5, 2027", "March 5, 2026"),
        ("Full-time MBA Admissions", "Evening MBA Admissions"),
    ],
)
def test_unmatched_mba_schedule_never_creates_rounds(old, new):
    record, html = _mba_page()
    result = _mba_catalog(record, html.replace(old, new))
    assert result.diagnostics["detailFailedProgrammeIds"] == [result.programmes[0].id]
    assert all(w.round == "Application deadline" for w in result.programmes[0].windows)
