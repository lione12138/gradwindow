from __future__ import annotations

import pytest

from gradwindow.programme_adapters.berkeley import CATALOG_URL, BerkeleyAdapter

CATALOG_HTML = """
<main>
  <div class="flyout" id="flyout_40717">
    <div class="flyout__header__text--department">
      <p>Electrical Engineering &amp; Computer Sciences</p>
    </div>
    <div class="flyout__header__text--title">
      <h2>Electrical Engineering &amp; Computer Sciences MEng</h2>
    </div>
    <div class="flyout__header__text--url">
      <a href="https://grad.berkeley.edu/program/electrical-engineering-computer-sciences-meng/">Open</a>
    </div>
    <div class="flyout__body__website">
      <a href="https://eecs.berkeley.edu/academics/graduate/industry-programs/">Visit website</a>
    </div>
    <div class="flyout__body__details--table">
      <div><div><p><strong>Departments</strong></p></div><div><p>Electrical Engineering &amp; Computer Sciences</p></div></div>
      <div><div><p><strong>Application Deadline</strong></p></div><div><p>January 14, 2026</p></div></div>
      <div><div><p><strong>Degrees Awarded</strong></p></div><div><p>Masters / Professional</p></div></div>
      <div><div><p><strong>Admit Terms</strong></p></div><div><p>Fall</p></div></div>
      <div><div><p><strong>Degree Types</strong></p></div><div><p>M.Eng</p></div></div>
    </div>
  </div>
  <div class="flyout" id="flyout_40900">
    <div class="flyout__header__text--department"><p>Design</p></div>
    <div class="flyout__header__text--title"><h2>Design MDes</h2></div>
    <div class="flyout__header__text--url">
      <a href="https://grad.berkeley.edu/program/design-mdes/">Open</a>
    </div>
    <div class="flyout__body__website">
      <a href="https://design.berkeley.edu/">Visit website</a>
    </div>
    <div class="flyout__body__details--table">
      <div><div><p><strong>Departments</strong></p></div><div><p>Design</p></div></div>
      <div><div><p><strong>Application Deadline</strong></p></div><div><p>January 6, 2026</p></div></div>
      <div><div><p><strong>Degrees Awarded</strong></p></div><div><p>Masters / Professional</p></div></div>
      <div><div><p><strong>Admit Terms</strong></p></div><div><p>Fall</p></div></div>
      <div><div><p><strong>Degree Types</strong></p></div><div><p>M.Des.</p></div></div>
    </div>
  </div>
  <div class="flyout" id="flyout_40901">
    <div class="flyout__header__text--department"><p>Information</p></div>
    <div class="flyout__header__text--title"><h2>Information and Data Science MIDS</h2></div>
    <div class="flyout__header__text--url">
      <a href="https://grad.berkeley.edu/program/information-data-science-mids/">Open</a>
    </div>
    <div class="flyout__body__website">
      <a href="https://ischool.berkeley.edu/programs/mids">Visit website</a>
    </div>
    <div class="flyout__body__details--table">
      <div><div><p><strong>Departments</strong></p></div><div><p>Information</p></div></div>
      <div><div><p><strong>Application Deadline</strong></p></div><div><p>See program website</p></div></div>
      <div><div><p><strong>Degrees Awarded</strong></p></div><div><p>Masters / Professional</p></div></div>
      <div><div><p><strong>Admit Terms</strong></p></div><div><p>Spring, Summer, Fall</p></div></div>
      <div><div><p><strong>Degree Types</strong></p></div><div><p>M.I.D.S.</p></div></div>
    </div>
  </div>
  <div class="flyout" id="flyout_20310">
    <div class="flyout__header__text--title"><h2>African American Studies PhD</h2></div>
    <div class="flyout__body__details--table">
      <div><div><p><strong>Degrees Awarded</strong></p></div><div><p>Doctoral / PhD</p></div></div>
      <div><div><p><strong>Application Deadline</strong></p></div><div><p>December 1, 2025</p></div></div>
    </div>
  </div>
</main>
"""


def test_berkeley_adapter_discovers_masters_and_reuses_existing_eecs_id() -> None:
    catalog = BerkeleyAdapter(minimum_expected_programmes=3).parse_catalog(CATALOG_HTML)

    assert catalog.application_opens_at is None
    assert [programme.id for programme in catalog.programmes] == [
        "berkeley-eecs-meng",
        "berkeley-40900-design-mdes",
        "berkeley-40901-information-data-science-mids",
    ]
    assert [programme.degree_type for programme in catalog.programmes] == [
        "MEng",
        "MDes",
        "MIDS",
    ]


def test_berkeley_adapter_captures_closing_date_without_inventing_opening() -> None:
    catalog = BerkeleyAdapter(minimum_expected_programmes=3).parse_catalog(CATALOG_HTML)
    by_id = {programme.id: programme for programme in catalog.programmes}
    eecs = by_id["berkeley-eecs-meng"]

    assert eecs.faculty == "Electrical Engineering & Computer Sciences"
    assert eecs.application_url == (
        "https://eecs.berkeley.edu/academics/graduate/industry-programs/meng/"
    )
    assert eecs.windows[0].opens_at is None
    assert eecs.windows[0].closes_at == "2026-01-14"
    assert eecs.windows[0].intake == "Fall admission"
    assert eecs.windows[0].source_url == eecs.source_url
    assert eecs.parse_status == "incomplete"
    assert eecs.retrieval_method == "official-graduate-program-directory"
    assert eecs.evidence_quality == "official-full-text"
    assert "exact application opening date" in eecs.deadline_text

    mids = by_id["berkeley-40901-information-data-science-mids"]
    assert mids.windows == []
    assert mids.parse_status == "no-deadline"
    assert "See program website" in mids.deadline_text


def test_berkeley_adapter_rejects_a_truncated_catalogue() -> None:
    with pytest.raises(ValueError, match="only contained 3 master's programmes"):
        BerkeleyAdapter(minimum_expected_programmes=4).parse_catalog(CATALOG_HTML)


def test_berkeley_adapter_uses_the_official_graduate_program_directory() -> None:
    assert CATALOG_URL == "https://grad.berkeley.edu/admissions/our-programs/"


MDES_PAGE = """
<title>Apply - Berkeley MDes</title>
<h2>Key Dates for Next Admissions Cycle</h2>
<p><span>Below are the specific admissions dates for applicants interested in
starting the program in Fall 2027:</span></p>
<ul>
<li><span>September 24, 2026 at 12:00pm PT: Application opens</span></li>
<li>January 6, 2027, 8:59 PM PST: Application closes</li>
<li>April 15, 2027: Deadline for admits to submit their Statement of Intent to Register (SIR)</li>
</ul>
"""
MDES_URL = "https://design.berkeley.edu/admissions/apply"


def _discover_mdes(detail):
    def fetch(url):
        if url == CATALOG_URL:
            return CATALOG_HTML.replace("January 6, 2026", "January 6, 2027")
        assert url == MDES_URL
        if detail is None:
            raise OSError("unavailable")
        return detail

    return BerkeleyAdapter(minimum_expected_programmes=3).parse_catalog_from_fetcher(
        fetch
    )


def test_mdes_dates_apply_only_to_the_matched_programme():
    catalog = _discover_mdes(MDES_PAGE)
    eecs, design, mids = catalog.programmes
    assert not catalog.warnings
    assert catalog.application_opens_at is None
    assert eecs.windows[0].opens_at is None
    assert not mids.windows
    (window,) = design.windows
    assert (window.opens_at, window.closes_at) == ("2026-09-24", "2027-01-06")
    assert window.intake == "Fall 2027"
    assert window.opens_at_basis == "official"
    assert window.source_url == MDES_URL
    assert window.applicant_categories == ["all"]
    assert design.application_url == "https://gradapp.berkeley.edu/apply/"
    assert "8:59 PM PST" in design.deadline_text


@pytest.mark.parametrize(
    "detail",
    [
        None,
        MDES_PAGE.replace("MDes", "MBA"),
        MDES_PAGE.replace("Fall 2027", "Fall 2028"),
        MDES_PAGE.replace("January 6", "January 7"),
        MDES_PAGE.replace("September 24", "September"),
        MDES_PAGE.replace("Application closes", "Scholarship application closes"),
        MDES_PAGE + MDES_PAGE,
    ],
)
def test_uncertain_mdes_details_preserve_the_directory_deadline_only(detail):
    catalog = _discover_mdes(detail)
    design = catalog.programmes[1]
    assert design.windows[0].opens_at is None
    assert design.windows[0].closes_at == "2027-01-06"
    assert design.parse_status == "incomplete"
    assert catalog.warnings[0]["sourceUrl"] == MDES_URL
