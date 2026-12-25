import pytest

from gradwindow.programme_adapters.base import InconsistentCatalogueError
from gradwindow.programme_adapters.cuhk import (
    APPLICATION_URL,
    CATALOG_URL,
    DIRECTORY_URL,
    HOME_URL,
    CUHKAdapter,
)

DETAIL = DIRECTORY_URL + "/medicine/msc-health"
BUSINESS_PORTAL = "https://apply.bschool.cuhk.edu.hk/"


def _pages(first="31 December 2026", second=None, *, modes=("Full-time", "Part-time")):
    columns = [first] if second is None else [first, second]
    headers = "".join(f'<div><div class="content-bg">{m}</div></div>' for m in modes)
    deadlines = "".join(
        f'<div class="field--name-field-programmes-ad-{letter}">{body}</div>'
        for letter, body in zip("ab", columns, strict=False)
    )
    return {
        CATALOG_URL: f"""
        <a href="/programmes">Programme Listing</a>
        <a href="{APPLICATION_URL}">Apply Now</a>
        <p>Admissions Events for 2026/27 Intake</p>
        <p>Application Commencement Date*: 1 September 2026 (Hong Kong time)</p>
        <div class="view-grouping">
          <div class="view-grouping-header">Faculty of Medicine</div>
          <div class="collapse-item">
            <div class="collapse-item-header"><span>Medicine</span></div>
            <div class="collapse-item-content"><div class="col-12">
              <h3>Taught Programmes</h3>
              <div class="MAinAnthropology">
                <div class="title-bg">MSc in Health</div>
                <div class="content-bg">{"<br/>".join(columns)}</div>
              </div>
            </div></div>
          </div>
        </div>""",
        HOME_URL: """<p>Applications for admission to the University’s postgraduate
        programmes for the 2027/2028 intake will open from 1 September 2026.</p>""",
        DIRECTORY_URL: '<a href="/programmes/medicine">Medicine</a>',
        DIRECTORY_URL + "/medicine": """
          <div class="TaughtProgrammes">
            <a href="/programmes/medicine/msc-health">MSc in Health</a>
          </div>""",
        DETAIL: f"""
          <h1>MSc in Health</h1>
          <div><div class="title-bg">Study Mode</div></div>{headers}
          <div><div class="title-bg">Application Deadline</div></div>{deadlines}
        """,
        APPLICATION_URL: "The following programmes have different websites for application.",
    }


def _catalog(pages):
    return CUHKAdapter(minimum_expected_programmes=1).parse_catalog_from_fetcher(
        pages.__getitem__
    )


def test_intake_requires_corresponding_announcement_and_date():
    pages = _pages("4<sup>th</sup> round: 31 December 2026")
    catalog = _catalog(pages)
    (w,) = catalog.programmes[0].windows
    assert (w.intake, w.round, w.opens_at, w.closes_at) == (
        "2027/28",
        "4th round",
        "2026-09-01",
        "2026-12-31",
    )
    assert w.source_url == DETAIL
    assert w.opens_at_basis == "official"
    assert HOME_URL in w.opening_evidence
    assert "4th round: 31 December 2026" in w.closing_evidence
    assert w.deadline_evidence.date_text == "31 December 2026"
    pages[HOME_URL] += pages[HOME_URL].replace("2027/2028", "2028/2029")
    with pytest.raises(InconsistentCatalogueError):
        _catalog(pages)
    pages = _pages()
    pages[HOME_URL] = (
        pages[HOME_URL].replace("2027/2028", "2028/2029").replace("2026", "2027")
    )
    with pytest.raises(InconsistentCatalogueError):
        _catalog(pages)
    pages[HOME_URL] = "<p>Admissions Events for 2027/28 Intake</p>"
    with pytest.raises(InconsistentCatalogueError):
        _catalog(pages)


def test_full_and_part_time_deadlines_stay_distinct():
    pages = _pages("Final round: 1 May 2027", "Final round: 31 May 2027")
    programme = _catalog(pages).programmes[0]
    assert [(w.round, w.closes_at) for w in programme.windows] == [
        ("Final round (Full-time)", "2027-05-01"),
        ("Final round (Part-time)", "2027-05-31"),
    ]
    assert all(w.applicant_categories == ["all"] for w in programme.windows)
    same = _catalog(_pages("31 May 2027", "31 May 2027")).programmes[0]
    assert len(same.windows) == 1
    assert same.windows[0].round == "Main application period"


def test_single_mode_and_residency_suffix_are_preserved():
    pages = _pages(
        "28 February 2027 (Non-local)<br>15 June 2027 (Local)", modes=("Part-time",)
    )
    programme = _catalog(pages).programmes[0]
    assert [
        (w.round, w.applicant_categories, w.closes_at) for w in programme.windows
    ] == [
        ("Non-local applicants (Part-time)", ["cuhk-non-local"], "2027-02-28"),
        ("Local applicants (Part-time)", ["cuhk-local"], "2027-06-15"),
    ]


def test_exception_portal_and_early_deadline_never_inherit_shared_opening():
    pages = _pages("31 July 2026 (Early Round)<br>31 March 2027")
    early, regular = _catalog(pages).programmes[0].windows
    assert early.opens_at is None
    assert regular.opens_at == "2026-09-01"
    pages[APPLICATION_URL] += f'<a href="{BUSINESS_PORTAL}">MSc in Health</a>'
    catalog = _catalog(pages)
    programme = catalog.programmes[0]
    assert programme.application_url == BUSINESS_PORTAL
    assert catalog.application_opens_at is None
    assert all(w.opens_at is None and w.deadline_evidence for w in programme.windows)
    pages[APPLICATION_URL] = pages[APPLICATION_URL].replace(
        BUSINESS_PORTAL, "https://example.org/"
    )
    with pytest.raises(InconsistentCatalogueError):
        _catalog(pages)


@pytest.mark.parametrize(
    "original,replacement",
    [
        ("MSc in Health", "MSc in Health Policy"),
        ("31 December 2026", "30 December 2026"),
        ("Study Mode", "Unspecified"),
        ("programmes-ad-a", "programmes-ad-b"),
    ],
)
def test_detail_disagreement_is_never_published(original, replacement):
    pages = _pages()
    pages[DETAIL] = pages[DETAIL].replace(original, replacement)
    with pytest.raises(InconsistentCatalogueError):
        _catalog(pages)


def test_same_label_at_two_dates_requires_a_mode_header_for_each_column():
    pages = _pages("Final round: 1 May 2027<br>Final round: 31 May 2027")
    with pytest.raises(InconsistentCatalogueError):
        _catalog(pages)


@pytest.mark.parametrize(
    "name", ["Medical Laboratory Sciences", "Artificial Intelligence and Communication"]
)
def test_course_specific_opening_blocks_a_shared_date(name):
    pages = {
        k: v.replace("MSc in Health", f"MSc in {name}") for k, v in _pages().items()
    }
    catalog = _catalog(pages)
    programme = catalog.programmes[0]
    assert programme.id in catalog.diagnostics["programmeOpeningReview"]
    if name == "Medical Laboratory Sciences":
        assert all(
            w.applicant_categories == ["cuhk-hk-resident"] for w in programme.windows
        )
    assert programme.windows and all(w.opens_at is None for w in programme.windows)
    assert catalog.application_opens_at is None
