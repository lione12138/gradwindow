import json

import pytest

from gradwindow import monitor
from gradwindow.http_client import FetchedPage
from gradwindow.programme_adapters import usc


def card(name, poid):
    return f"""<li><button><span class="item-title">{name}</span></button>
    <div class="accordion-panel"><h4>Master's Degree | Psychology</h4>
    <a href="http://catalogue.usc.edu/preview_program.php?catoid=7&poid=8">Reference</a>
    <a href="https://catalogue.usc.edu/preview_program.php?catoid=22&amp;poid={poid}">Course Catalogue</a></div></li>"""


def test_usc_current_cards_ignore_inline_references_and_wrong_degree_labels():
    page = (
        card("Applied Psychology (MS)", 1)
        + card("Building Technology (MBTech)", 2)
        + card("Literature (PhD)", 3)
    )
    rows = usc.USCAdapter(2).parse_catalog(page).programmes
    assert [x.name for x in rows] == [
        "Applied Psychology (MS)",
        "Building Technology (MBTech)",
    ]
    assert rows[0].source_url.endswith("catoid=22&poid=1")


@pytest.mark.parametrize(
    "target",
    [
        "https://other.example/",
        "https://www.usc.edu/graduate-professional/page/3/",
        "http://www.usc.edu/graduate-professional/page/2/",
    ],
)
def test_usc_no_skipped_or_offsite_pages(target):
    page = (
        card("Applied Psychology (MS)", 1)
        + f'<nav class="pager"><a rel="next" href="{target}">Next page</a></nav>'
    )
    with pytest.raises(ValueError):
        usc.USCAdapter(1).parse_catalog_from_fetcher(lambda _: page)


def test_usc_rejects_external_duplicate_or_missing_catalogue_records():
    row = card("Applied Psychology (MS)", 1)
    for page in [
        row + row,
        row + card("Test (MS)", 1),
        row.replace("catalogue.usc.edu", "other.example"),
        row.replace("catoid=22", "catoid=21"),
    ]:
        with pytest.raises(ValueError):
            usc.USCAdapter(1).parse_catalog_from_fetcher(lambda _, html=page: html)


PSY = """<title>Admissions - Master of Science in Applied Psychology</title>
<table><tr><td>Modality</td><td>Application Deadlines</td><td>Admission Information Session</td></tr>
<tr><td>On Campus</td><td>Fall 2027 Application Opens September 1, 2026
Priority Consideration: January 3, 2027 Regular Decision: March 1, 2027</td><td>TBD</td></tr>
<tr><td>Online</td><td>Spring 2027 Deadline: November 29, 2026
Summer 2027 Opens: January 1, 2027; Deadline: April 1, 2027
Fall 2027 Opens: April 1, 2027; Deadline: July 16, 2027</td><td></td></tr></table>"""


def test_usc_psychology_preserves_modality_and_omits_incomplete_spring():
    rows = (
        usc.USCAdapter(1)
        .parse_catalog_from_fetcher(
            {
                usc.CATALOG_URL: card("Applied Psychology (MS)", 1),
                usc.PSYCH_URL: PSY,
            }.__getitem__
        )
        .programmes
    )
    (row,) = rows
    assert row.faculty == "Psychology"
    assert [(w.intake, w.opens_at, w.closes_at) for w in row.windows] == [
        ("Fall 2027", "2026-09-01", "2027-01-03"),
        ("Fall 2027", "2026-09-01", "2027-03-01"),
        ("Summer 2027", "2027-01-01", "2027-04-01"),
        ("Fall 2027", "2027-04-01", "2027-07-16"),
    ]
    assert all(
        w.source_url == usc.PSYCH_URL and w.opens_at_basis == "official"
        for w in row.windows
    )
    assert "Online" in row.windows[-1].round
    assert "campus" in row.windows[0].round.lower()


@pytest.mark.parametrize(
    "broken", ["2027", "Priority Consideration", "On Campus", "Applied Psychology"]
)
def test_usc_rejects_wrong_modality_incomplete_table_or_stale_year(broken):
    with pytest.raises(ValueError):
        usc._psych_windows(PSY.replace(broken, "2025"))


def design_html():
    blocks = [
        {"text": line}
        for line in [
            "How to Apply",
            "For Spring 2027",
            "Applications for Spring 2027 open on June 23, 2026. Apply via USC's Graduate Application portal.",
            "August 3, 2026 (EOD, Pacific Time) is the Priority Application Deadline for guaranteed departmental merit scholarship consideration.",
            "September 8, 2026 (EOD, Pacific Time) is the Final Application Deadline.",
            "For Fall 2027",
            "Applications for Fall 2027 open on September 1, 2026. Apply via USC's Graduate Application portal.",
            "January 20, 2027 (EOD, Pacific Time) is the Priority Application Deadline for guaranteed departmental merit scholarship consideration.",
            "March 8, 2027 (EOD, Pacific Time) is the Final Application Deadline.",
        ]
    ]
    page = {
        "uid": "apply-on-campus-msidbt",
        "data": {"body": [{"primary": {"text": blocks}}]},
    }
    data = json.dumps({"props": {"pageProps": {"page": page}}})
    return f'<script id="__NEXT_DATA__" type="application/json">{data}</script>'


def test_usc_design_reads_only_the_on_campus_deadline_section():
    html = design_html()
    windows = usc._design_windows(html)
    assert [w.closes_at for w in windows] == [
        "2026-08-03",
        "2026-09-08",
        "2027-01-20",
        "2027-03-08",
    ]
    assert [w.intake for w in windows] == ["Spring 2027"] * 2 + ["Fall 2027"] * 2
    for bad in [
        html.replace("March 8", "January 1"),
        html.replace("on-campus", "online"),
        html.replace("Fall 2027", "Fall 2026"),
    ]:
        with pytest.raises(ValueError):
            usc._design_windows(bad)


def test_usc_one_failed_deadline_preserves_the_other_department():
    page = card("Applied Psychology (MS)", 1) + card(
        "Integrated Design, Business and Technology (MS)", 2
    )
    catalog = usc.USCAdapter(2).parse_catalog_from_fetcher(
        {
            usc.CATALOG_URL: page.replace("Course Catalogue", "View Details"),
            usc.PSYCH_URL: PSY,
            usc.DESIGN_URL: "Invalid",
        }.__getitem__
    )
    psychology, design = catalog.programmes
    assert len(psychology.windows) == 4 and not design.windows
    assert catalog.diagnostics["detailFailedProgrammeIds"] == [design.id]
    assert catalog.warnings[0]["sourceUrl"] == usc.DESIGN_URL


def test_usc_monitor_scopes_live_design_rounds_and_rejects_mismatches(monkeypatch):
    html = design_html()
    page = FetchedPage(
        html, html.encode(), usc.DESIGN_URL, 200, "text/html", "utf-8", len(html), False
    )
    monkeypatch.setattr(monitor, "fetch_page", lambda *a, **kw: page)
    row = {
        "id": "priority",
        "universityId": usc.USCAdapter.university_id,
        "scopeType": "programme",
        "scopeId": "usc-integrated-design-business-and-technology-ms-ms",
        "sourceUrl": usc.DESIGN_URL,
        "applicationUrl": usc.DESIGN_URL,
        "intake": "Fall 2027",
        "round": "On-campus merit scholarship priority",
        "applicantCategories": ["all"],
        "opensAt": "2026-09-01",
        "closesAt": "2027-01-20",
    }
    final = dict(
        row, id="final", round="On-campus final deadline", closesAt="2027-03-08"
    )

    def check(*records):
        return monitor.check_university(
            {"homepageUrl": usc.DESIGN_URL, "evidenceRecords": records}, None, True
        )

    result = check(row, final)
    assert (
        result["status"] == "ok" and result["contentHash"] != monitor.EMPTY_FINGERPRINT
    )
    contexts = result["evidenceByRecord"]
    assert "January 20" in contexts["priority"]["excerpt"]
    assert "March 8" not in contexts["priority"]["excerpt"]
    assert "March 8" in contexts["final"]["excerpt"]
    assert "January 20" not in contexts["final"]["excerpt"]
    for proof in contexts.values():
        assert "September 1, 2026" in proof["excerpt"]
        assert "Spring" not in proof["excerpt"]
    for mismatch in [
        {"closesAt": "2027-03-08"},
        {"scopeId": "other-programme"},
        {"deadlineSemantics": "before"},
        {"applicantCategories": ["international"]},
        {"intake": "Spring 2027"},
    ]:
        assert check(row | mismatch)["status"] == "error"
    page.body = html + html
    assert check(row)["status"] == "error"
    page.body = html
    page.truncated = True
    assert check(row)["status"] == "error"
    page.truncated = False
    page.final_url = usc.PSYCH_URL
    assert check(row)["status"] == "error"
