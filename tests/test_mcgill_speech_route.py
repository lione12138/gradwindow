import pytest

from gradwindow.programme_adapters.mcgill import CYCLE_URL, SITEMAP_URL, McGillAdapter

PROGRAMME = (
    "https://www.mcgill.ca/gradapplicants/program/"
    "communication-sciences-and-disorders-msc-non-thesis"
)
SCHOOL = "https://www.mcgill.ca/scsd/programs/slp/how-apply/application-0"
DETAIL = """
<h1>Communication Sciences and Disorders (M.Sc.A.)</h1>
<h2>Program Description</h2>
<p>Communication Sciences &amp; Disorders (Non-Thesis): Speech-Language Pathology</p>
<table>
<tr><th>Intake</th><th>Applications Open</th><th>Application Deadline - International</th>
<th>Application Deadline - Domestic</th></tr>
<tr><td>FALL</td><td>September 15</td><td>January 15</td><td>January 10</td></tr>
</table>
"""
NOTICE = """
<h1>MScA Admissions Cycle</h1>
<div class="field-name-body">
<ul><li>Applications for Fall 2027 will open on September 15<sup>th</sup>, 2026</li>
<li>January 15 - Application deadline</li></ul>
<p>We will not be able to accept applications from non-Canadians who do not
already live in Canada at the time of application.</p>
<p>If you are a non-Canadian currently living in Canada as of January 15th, 2027,
please contact scsd [at] mcgill.ca with proof of residence for special permission to apply.</p>
</div>
"""


def _discover(notice=NOTICE, detail=DETAIL):
    pages = {
        CYCLE_URL: "Admission in September 2027. September 15, 2026 to June 15, 2027.",
        SITEMAP_URL: f"<urlset><url><loc>{PROGRAMME}</loc></url></urlset>",
        PROGRAMME: detail,
        SCHOOL: notice,
    }
    return McGillAdapter(minimum_expected_programmes=1).parse_catalog_from_fetcher(
        pages.__getitem__
    )


def test_scoped_route_uses_school_permission_and_matching_term():
    catalog = _discover()
    route, domestic = catalog.programmes[0].windows
    assert route.applicant_categories == ["mcgill-international-in-canada-permission"]
    assert route.source_url == SCHOOL
    assert route.opens_at_basis == "official"
    assert (route.intake, route.opens_at, route.closes_at) == (
        "Fall 2027",
        "2026-09-15",
        "2027-01-15",
    )
    assert "Fall 2027" in route.opening_evidence
    assert "special permission" in route.closing_evidence
    assert domestic.applicant_categories == ["domestic-students"]
    assert domestic.closes_at == "2027-01-10"
    assert domestic.source_url == PROGRAMME
    assert not catalog.warnings


@pytest.mark.parametrize(
    ("notice", "detail"),
    [
        ("", DETAIL),
        (NOTICE.replace("Fall 2027", "Fall 2026"), DETAIL),
        (NOTICE.replace("September 15", "September 16"), DETAIL),
        (NOTICE.replace("January 15 -", "January 16 -"), DETAIL),
        (NOTICE.replace("15th, 2027", "15th, 2026"), DETAIL),
        (NOTICE.replace("already live", "currently live"), DETAIL),
        (NOTICE.replace("proof of residence", "grades"), DETAIL),
        (NOTICE.replace("for special permission", "for further information"), DETAIL),
        (
            NOTICE.replace("</ul>", "<li>January 16 - Application deadline</li></ul>"),
            DETAIL,
        ),
        (NOTICE, DETAIL.replace("January 15", "February 15")),
        (NOTICE, DETAIL.replace("Speech-Language Pathology", "Audiology")),
        (NOTICE, DETAIL.replace("FALL", "FALL 2026")),
        (NOTICE, DETAIL.replace("January 15", "January 15, 2028")),
        (
            NOTICE,
            DETAIL.replace(
                "</table>",
                "<tr><td>FALL</td><td>September 15</td><td>January 31</td>"
                "<td>January 31</td></tr></table>",
            ),
        ),
        (NOTICE.replace("</div>", "<p>Applications are closed.</p></div>"), DETAIL),
    ],
)
def test_missing_or_conflicting_evidence_never_reinstates_generic_route(notice, detail):
    catalog = _discover(notice, detail)
    assert [w.applicant_categories for w in catalog.programmes[0].windows] == [
        ["domestic-students"]
    ]
    assert [warning["sourceUrl"] for warning in catalog.warnings] == [SCHOOL]
