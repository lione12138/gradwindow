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


REQUIREMENTS = "https://grad.berkeley.edu/admissions/application-process/requirements/"
FALL_OPEN = """
<p>For Fall 2027 admissions, the application will open on September 24, 2026
at 12:00 pm Pacific Time.</p>"""
BIOENG = "https://bioeng.berkeley.edu/meng/application-instructions"
BIOENG_PAGE = """
<p>Applications for Fall 2027 are due January 6, 2027 at 8:59pm (PST).</p>
<a href="https://grad.berkeley.edu/admissions/steps-to-apply/apply/">online application</a>"""


def _one_course(
    slug, details, term="Fall", deadline="January 6, 2027", opening=FALL_OPEN
):
    html = (
        CATALOG_HTML.replace("electrical-engineering-computer-sciences-meng", slug)
        .replace("January 14, 2026", deadline)
        .replace(">Fall<", f">{term}<")
    )
    pages = {CATALOG_URL: html, REQUIREMENTS: opening, MDES_URL: MDES_PAGE, **details}
    catalog = BerkeleyAdapter(3).parse_catalog_from_fetcher(pages.__getitem__)
    assert catalog.application_opens_at is None
    return catalog.programmes[0]


def test_berkeley_grad_division_opening_needs_a_matched_application_route():
    programme = _one_course("bioengineering-meng", {BIOENG: BIOENG_PAGE})
    (window,) = programme.windows
    assert (window.intake, window.opens_at, window.closes_at) == (
        "Fall 2027",
        "2026-09-24",
        "2027-01-06",
    )
    assert window.source_url == BIOENG
    assert window.opens_at_basis == "official"
    assert REQUIREMENTS in programme.deadline_text
    assert programme.application_url == "https://gradapp.berkeley.edu/apply/"


@pytest.mark.parametrize(
    "page, opening, term",
    [
        (BIOENG_PAGE.replace("Fall 2027", "Fall 2028"), FALL_OPEN, "Fall"),
        (BIOENG_PAGE.replace("January 6", "January 7"), FALL_OPEN, "Fall"),
        (
            BIOENG_PAGE.replace("grad.berkeley.edu", "elsewhere.example"),
            FALL_OPEN,
            "Fall",
        ),
        (BIOENG_PAGE, FALL_OPEN + FALL_OPEN, "Fall"),
        (BIOENG_PAGE, FALL_OPEN.replace("Fall 2027", "Fall 2028"), "Fall"),
        (BIOENG_PAGE, FALL_OPEN, "Summer"),
        (
            BIOENG_PAGE.replace("steps-to-apply/apply/", "").replace(
                "online application", "Admissions home"
            ),
            FALL_OPEN,
            "Fall",
        ),
    ],
)
def test_berkeley_never_extrapolates_a_fall_opening(page, opening, term):
    programme = _one_course(
        "bioengineering-meng", {BIOENG: page}, term, opening=opening
    )
    assert programme.windows[0].opens_at is None
    assert programme.windows[0].intake == f"{term} admission"


def test_berkeley_separate_statistics_schedule_needs_both_dates():
    url = "https://statistics.berkeley.edu/academics/masters"
    schedule = """
    <p>Applications for Fall 2027 Are Open! F27 Applications Open: September 24, 2026
    Application Deadline: 01/06/2027</p>"""
    result = _one_course("statistics-and-data-science-ma", {url: schedule}, opening="")
    assert result.windows[0].opens_at == "2026-09-24"
    assert result.windows[0].intake == "Fall 2027"
    result = _one_course(
        "statistics-and-data-science-ma", {url: schedule.replace("01/06", "01/07")}
    )
    assert result.windows[0].opens_at is None
    stale = _one_course(
        "statistics-and-data-science-ma", {url: schedule.replace("F27", "F26")}
    )
    assert stale.windows[0].opens_at is None


def test_berkeley_development_practice_uses_its_own_cycle_opening():
    url = "https://gspp.berkeley.edu/programs/master-of-development-practice-mdp/applying-for-the-mdp"
    text = """The final application deadline for the Fall 2027 admissions cycle is February 23, 2027.
    The Fall 2027 application will open on October 1, 2026.
    <a href="https://gradapp.berkeley.edu/apply/">Apply</a>"""
    slug = "development-practice-mdp"
    result = _one_course(slug, {url: text}, deadline="February 23, 2027")
    assert result.windows[0].opens_at == "2026-10-01"
    stale = text.replace("The Fall 2027 application", "The Fall 2026 application")
    result = _one_course(slug, {url: stale}, deadline="February 23, 2027")
    assert result.windows[0].opens_at is None


def test_berkeley_financial_engineering_uses_the_published_spring_cycle():
    url = "https://mfe.haas.berkeley.edu/admissions"
    page = """
    Berkeley Haas MFE offers a one-year full-time program and a two-year Flex option.
    Both programs start in the spring. Spring 2028 Application
    Round 1 Deadline: December 1, 2026, 9:00 a.m. ET
    Round 2 Deadline: January 27, 2027, 9:00 a.m. ET
    Round 3 Deadline: April 1, 2027, 9:00 a.m. ET
    Round 4 Deadline: July 1, 2027, 9:00 a.m. ET
    Late applications accepted until July 15, 2027.
    """
    programme = _one_course(
        "master-of-financial-engineering-mfe", {url: page}, "Spring", "July 1, 2027"
    )
    assert [(w.intake, w.round, w.closes_at) for w in programme.windows][-3:] == [
        ("Spring 2028", "Round 2", "2027-01-27"),
        ("Spring 2028", "Round 3", "2027-04-01"),
        ("Spring 2028", "Round 4", "2027-07-01"),
    ]
    assert all(w.opens_at is None for w in programme.windows)
    assert all(w.applicant_categories == ["all"] for w in programme.windows)
    flex = "master-of-financial-engineering-mfe-2-year-part-time"
    faq = """The application deadlines are the same as for the full-time option.
        Since the two-year Berkeley MFE Flex is a part-time online program,
        we are unable to assist with or issue an F-1 student visa."""
    for policy in ("", faq.replace("unable", "able"), faq.replace("same", "different")):
        held = _one_course(
            flex, {url: page, url + "/faq": policy}, "Spring", "July 1, 2027"
        )
        assert held.windows[0].intake == "Spring admission"
    restricted = _one_course(
        flex, {url: page, url + "/faq": faq}, "Spring", "July 1, 2027"
    )
    assert len(restricted.windows) == 4
    assert all(
        w.applicant_categories == ["no-f1-sponsorship-required"]
        for w in restricted.windows
    )
    assert url + "/faq" in restricted.deadline_text


def test_berkeley_matches_architecture_to_its_own_deadline_block():
    url = "https://ced.berkeley.edu/admissions/graduate-admissions"
    page = """<p>For the following fall term only, submit your application through UC Berkeley’s Graduate Division.</p>
    <h3>Deadline: January 5, 2027</h3>Master of Architecture (MArch)
    <h3>Deadline: January 22, 2027</h3>Other programme"""
    result = _one_course("architecture-march", {url: page}, deadline="January 5, 2027")
    assert result.windows[0].opens_at == "2026-09-24"
    other = _one_course("architecture-march", {url: page}, deadline="January 22, 2027")
    assert other.windows[0].opens_at is None


def test_berkeley_mba_meng_only_uses_the_two_allowed_haas_rounds():
    url = "https://mba.haas.berkeley.edu/admissions"
    pages = {
        url: """<h2>2026-2027 Application Deadlines</h2>Round 1 Deadline: September 10, 2026
            Round 2 Deadline: January 7 , 2027 Decision: March 25, 2027
            Round 3 Deadline: April 1 , 2027""",
        url + "/uc-advantage": f"""Full-time MBA Program for Fall 2027 enrollment.
            There are three <a href="{url}">Application Deadlines</a>""",
        url
        + "/concurrent-degree-applicants": """<p>MBA/MEng program applicants must complete the MBA application form
            and must apply in Round 1 or Round 2.</p>""",
    }
    slug = "business-administration-bioengineering-mba-meng"
    result = _one_course(slug, pages, deadline="January 7, 2027")
    assert [(w.round, w.closes_at, w.opens_at) for w in result.windows] == [
        ("Round 1", "2026-09-10", None),
        ("Round 2", "2027-01-07", None),
    ]
    stale = {
        **pages,
        url: pages[url].replace("September 10, 2026", "September 10, 2025"),
    }
    assert (
        _one_course(slug, stale, deadline="January 7, 2027").windows[0].intake
        == "Fall admission"
    )
    del pages[url + "/concurrent-degree-applicants"]
    assert (
        _one_course(slug, pages, deadline="January 7, 2027").windows[0].intake
        == "Fall admission"
    )


@pytest.mark.parametrize(
    "bad",
    [
        "https://design.berkeley.edu/\nhttps://grad.berkeley.edu/apply/",
        "https://design.berkeley.edu/MS:https://grad.berkeley.edu/apply/",
        "https://design.berkeley.edu/course name",
    ],
)
def test_berkeley_falls_back_to_programme_page_on_combined_website_urls(bad):
    adapter = BerkeleyAdapter(minimum_expected_programmes=1)
    catalog = adapter.parse_catalog(
        CATALOG_HTML.replace('href="https://design.berkeley.edu/"', f'href="{bad}"')
    )
    design = next(p for p in catalog.programmes if p.degree_type == "MDes")
    assert design.application_url == design.source_url


def test_berkeley_mpa_does_not_offer_the_restricted_final_round_to_everyone():
    url = "https://gspp.berkeley.edu/programs/masters-of-public-affairs-mpa/apply-for-the-mpa"
    page = """<p>Our online application for the student cohort beginning May 2027 will be available
        on September 24th, 2026. Applications are submitted through the Graduate Division using
        the Summer 2027 Application.</p>
        Round: Online Application submitted by: Decision Released:
        One December 1, 2026 (Best option for International applicants given visa processing times) Late January
        Two February 1, 2027 Early-March Final March 1, 2027 Mid-March
        International applicants requiring F-1 or J-1 visas must apply by either the Round One or Round Two deadlines."""
    result = _one_course("public-affairs-mpa", {url: page}, "Summer", "March 1, 2027")
    assert [(w.round, w.intake, w.opens_at, w.closes_at) for w in result.windows] == [
        ("Round 1", "Summer 2027", "2026-09-24", "2026-12-01"),
        ("Round 2", "Summer 2027", "2026-09-24", "2027-02-01"),
        ("Final deadline", "Summer 2027", "2026-09-24", "2027-03-01"),
    ]
    assert [w.applicant_categories for w in result.windows] == [
        ["all"],
        ["all"],
        ["no-f1-j1-visa-required"],
    ]
    for old, new in [
        ("One December 1, 2026", "One December 1, 2027"),
        ("must apply by either", "may apply by either"),
        ("Final March 1, 2027", "Final April 1, 2027"),
    ]:
        changed = _one_course(
            "public-affairs-mpa",
            {url: page.replace(old, new)},
            "Summer",
            "March 1, 2027",
        )
        assert all(w.opens_at is None for w in changed.windows)
