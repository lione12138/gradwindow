import pytest
from bs4 import BeautifulSoup

from gradwindow.programme_adapters import pittsburgh as pitt


def card(name, path, description=""):
    return f"""<div class="views-row">
        <div class="degree-field-school">School of Health &amp; Rehabilitation Sciences</div>
        <h2 class="degree-field-title">{name}</h2>
        <div class="degree-field-body">{description}</div>
        <div class="degree-listing-right"><a href="https://www.shrs.pitt.edu{path}">Details &amp; Requirements</a>
        <a href="https://example.org">Request Information</a></div></div>"""


def page(*rows):
    return """<select id="edit-level"><option value="62" selected>Master's</option></select>
        <ul class="pagination"><li class="active">1</li></ul>""" + "".join(rows)


def sources():
    return {
        pitt.CATALOG_URL: page(
            card("Master of Science in Health Informatics", "/academics/him/hims/"),
            card("Master of Science in Sports Science", "/academics/smn/msss/"),
        ),
        pitt.ADMISSIONS_URL: "Applications for admission are managed by 14 graduate and professional schools.",
        pitt.HEALTH_URL: """<h1>Health Informatics (MS)</h1><h6>Application Opens</h6>
         On-campus September 15, 2026 Online The application is open year-round.
         Fall 2027: September 15, 2026 Spring 2027: March 1, 2026
         <h6>Application Closes</h6>On-campus - International Student (F-1) May 1, 2027
         On-campus - Domestic Student August 1, 2027 Online - Spring 2027 Start December 10, 2026
         Online - Fall 2027 Start August 1, 2027<h6>How to Apply</h6>GradCAS.
         On-Campus <a href="https://gradcas2027.cas.myliaison.com/applicant/login">Fall 2027</a> Online Fall 2027""",
        pitt.SPORTS_URL: """<h1>Sports Science (MS)</h1>
          Application Opens September 15, 2026 Application Closes International Applicants May 1, 2027
          Domestic Applicants July 15, 2027 How to Apply GradCAS.
          <a href="https://gradcas2027.cas.myliaison.com/applicant/login">Apply Now</a>""",
        pitt.INTERNATIONAL_URL: """<a href="/academics/smn/msss/">Sports Science</a>
          Application for Graduate Programs Fall 2027 The deadline for graduate programs is May 1, 2027. Exceptions vary by program.""",
    }


def test_pitt_preserves_ids_and_limits_campus_deadlines():
    result = pitt.PittsburghAdapter(
        minimum_expected_programmes=2
    ).parse_catalog_from_fetcher(sources().__getitem__)
    health, sports = result.programmes
    assert health.id == "pittsburgh-health-informatics-ms"
    assert sports.id == "pittsburgh-sports-science-ms"
    assert [w.closes_at for w in health.windows] == ["2027-05-01", "2027-08-01"]
    assert [w.closes_at for w in sports.windows] == ["2027-05-01", "2027-07-15"]
    for p in result.programmes:
        assert [w.applicant_categories for w in p.windows] == [
            ["international-students"],
            ["domestic-students"],
        ]
        assert all(
            w.opens_at == "2026-09-15" and w.opens_at_basis == "official"
            for w in p.windows
        )
    assert all("campus" in w.round.lower() for w in health.windows)


@pytest.mark.parametrize("replacement", ["Doctorate", "Master's"])
def test_pitt_rejects_wrong_filter_or_offsite_details(replacement):
    source = sources()
    html = source[pitt.CATALOG_URL].replace("Master's", replacement)
    if replacement == "Master's":
        html = html.replace("www.shrs.pitt.edu", "pitt.edu.example.org")
    source[pitt.CATALOG_URL] = html
    with pytest.raises(ValueError):
        pitt.PittsburghAdapter(
            minimum_expected_programmes=2
        ).parse_catalog_from_fetcher(source.__getitem__)


def test_pitt_variants_not_collapsed_and_repeated_ids_rejected():
    name = "Master of Science in Physician Assistant Studies"
    rows = pitt._finder_rows(
        BeautifulSoup(
            page(
                card(name, "/academics/pas/pashybrid/"),
                card(name, "/academics/pas/pas-ms/"),
            ),
            "html.parser",
        ),
        0,
    )
    assert {p.id for p in rows} == {
        "pittsburgh-physician-assistant-studies-ms-hybrid-program",
        "pittsburgh-physician-assistant-studies-residential-program-ms",
    }
    source = sources()
    source[pitt.CATALOG_URL] += card(
        "Master of Science in Health Informatics", "/academics/him/hims/"
    )
    with pytest.raises(ValueError):
        pitt.PittsburghAdapter(
            minimum_expected_programmes=3
        ).parse_catalog_from_fetcher(source.__getitem__)


def test_pitt_follows_only_the_next_filtered_page():
    source = sources()
    source[pitt.CATALOG_URL] += (
        "".join(
            card(f"Master of Arts in Example {i}", f"/example-{i}/") for i in range(18)
        )
        + '<a href="?level=62&amp;page=1" rel="next">Next</a>'
    )
    source[pitt.CATALOG_URL + "&page=1"] = page(
        card("Master of Science in Accounting", "/accounting/"),
        card(
            "Master of Science in Pharmaceutical Sciences",
            "/programs/grad/ms_nonthesis.php",
        ),
        card(
            "Master of Science in Pharmaceutical Sciences",
            "/academics/pharmaceutical-science-graduate-programs/ms-thesis-program",
        ),
    ).replace('class="active">1', 'class="active">2')
    catalog = pitt.PittsburghAdapter(
        minimum_expected_programmes=23
    ).parse_catalog_from_fetcher(source.__getitem__)
    assert len(catalog.programmes) == 23
    assert {
        p.id
        for p in catalog.programmes
        if p.id.startswith("pittsburgh-pharmaceutical-")
    } == {
        "pittsburgh-pharmaceutical-sciences-ms-thesis-based",
        "pittsburgh-pharmaceutical-sciences-non-thesis-ms",
    }


def test_pitt_truncated_catalogue_and_pagination_drift_fail():
    source = sources()
    with pytest.raises(ValueError):
        pitt.PittsburghAdapter().parse_catalog_from_fetcher(source.__getitem__)
    source[pitt.CATALOG_URL] += '<a href="?level=63&page=1" rel="next">Next</a>'
    with pytest.raises(ValueError):
        pitt.PittsburghAdapter(
            minimum_expected_programmes=2
        ).parse_catalog_from_fetcher(source.__getitem__)


def test_pitt_does_not_borrow_other_deadlines_when_terms_drift():
    source = sources()
    source[pitt.INTERNATIONAL_URL] = source[pitt.INTERNATIONAL_URL].replace(
        "Fall 2027", "Fall 2026"
    )
    source[pitt.HEALTH_URL] = source[pitt.HEALTH_URL].replace(
        "On-campus September", "On-campus early September"
    )
    result = pitt.PittsburghAdapter(
        minimum_expected_programmes=2
    ).parse_catalog_from_fetcher(source.__getitem__)
    assert not any(p.windows for p in result.programmes)
    assert set(result.diagnostics["detailFailedProgrammeIds"]) == {
        p.id for p in result.programmes
    }
