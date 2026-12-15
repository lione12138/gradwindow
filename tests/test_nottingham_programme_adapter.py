import pytest

from gradwindow.programme_adapters.nottingham import NottinghamAdapter


def test_course_cards_supply_awards_when_urls_do_not():
    html = """
    <div class="courseDescription"><h3>Cyber Security MSc</h3>
    <a href="/pgstudy/course/taught/cybersecurity"></a></div>
    <div class="courseDescription"><h3>Medical Education MMedSci/PGDip/PGCert</h3>
    <a href="/pgstudy/course/taught/medical-education-mmedsci"></a></div>
    <div class="courseDescription"><h3>Primary PGCE</h3>
    <a href="/pgstudy/course/taught/primary-pgce"></a></div>
    <div class="courseDescription"><h3>Cyber Security PhD</h3>
    <a href="/pgstudy/course/research/cybersecurity"></a></div>
    """
    adapter = NottinghamAdapter(minimum_expected_programmes=2)
    programmes = adapter.parse_pages([html, html]).programmes
    assert [p.name for p in programmes] == [
        "Cyber Security MSc",
        "Medical Education MMedSci/PGDip/PGCert",
    ]
    assert [p.degree_type for p in programmes] == ["MSC", "MMEDSCI"]
    assert all(not p.windows for p in programmes)


PAGE = """
<a href="/pgstudy/course/taught/accounting-and-finance-msc"><span>Accounting and Finance MSc</span></a>
<a href="/pgstudy/course/taught/applied-linguistics-ma"><span>Applied Linguistics MA</span></a>
<a href="/pgstudy/course/research/american-studies-phd"><span>American Studies PhD</span></a>
"""


@pytest.mark.parametrize("award", ["MArch", "MPA", "MSc"])
def test_award_in_card_keeps_url_slug_and_official_host(award):
    card = (
        f'<div class="courseDescription"><h3>Example {award}</h3>'
        '<a href="/pgstudy/course/taught/example"></a></div>'
    )
    external = card.replace("/pgstudy/", "https://example.com/pgstudy/")
    programme = (
        NottinghamAdapter(minimum_expected_programmes=1)
        .parse_pages([card, external])
        .programmes[0]
    )
    assert programme.id == "nottingham-example"
    assert programme.degree_type == award.upper()
    assert (
        programme.source_url
        == "https://www.nottingham.ac.uk/pgstudy/course/taught/example"
    )


def test_nottingham_adapter_keeps_taught_masters_and_deduplicates_pages() -> None:
    catalog = NottinghamAdapter(minimum_expected_programmes=2).parse_pages([PAGE, PAGE])

    assert [item.name for item in catalog.programmes] == [
        "Accounting and Finance MSc",
        "Applied Linguistics MA",
    ]
    assert all("/taught/" in item.source_url for item in catalog.programmes)


def test_nottingham_adapter_rejects_a_truncated_catalogue() -> None:
    with pytest.raises(ValueError, match="expected at least 3"):
        NottinghamAdapter(minimum_expected_programmes=3).parse_pages([PAGE])


def test_nottingham_uses_current_taught_cards_and_official_research_pages() -> None:
    taught = """
      <a href="/study/postgraduate-taught/courses/2027/accounting-and-finance-msc.html">
        <span class="body-small">Faculty of Social Sciences</span>
        <h3 class="cmp-tile__title">Accounting and Finance MSc</h3>
        <span>Entry 2:1 Full-time Start Sep 2027</span>
      </a>
      <a href="/study/postgraduate-taught/courses/2027/advanced-computer-science-artificial-intelligence-msc.html">
        <h3 class="cmp-tile__title">Advanced Computer Science or Advanced Computer Science (Artificial Intelligence) MSc</h3>
      </a>
      <a href="/study/postgraduate-taught/courses/2027/computer-science-artificial-intelligence-2-year-msc.html">
        <h3 class="cmp-tile__title">Computer Science or Computer Science (Artificial Intelligence) (2-year) MSc</h3>
      </a>
      <a href="/study/postgraduate-taught/courses/2027/architecture-with-collaborative-practice-research-arb-riba-part.html">
        <h3 class="cmp-tile__title">Architecture with Collaborative Practice Research (ARB/RIBA Part 2) MArch</h3>
      </a>
      <a href="/study/postgraduate-taught/courses/2027/veterinary-medicine-and-surgery-wildlife-pgcert.html">
        <h3 class="cmp-tile__title">Veterinary Medicine and Surgery - Wildlife PGCert</h3>
      </a>
      <a href="https://example.edu/study/postgraduate-taught/courses/2027/misleading-msc.html">
        <h3 class="cmp-tile__title">Unofficial MSc</h3>
      </a>
    """
    research = """
      <a href="/pgstudy/courses/courses.aspx?letter=T&amp;year=2027&amp;level=research">T</a>
      <a href="https://example.edu/pgstudy/courses/courses.aspx?letter=X">X</a>
    """
    letter = """
      <div class="courseDescription"><h3>Theology MRes</h3>
        <a href="/pgstudy/course/research/theology-mres"></a>
      </div>
    """
    pages = {
        "https://www.nottingham.ac.uk/study/postgraduate-taught/courses.html": taught,
        "https://www.nottingham.ac.uk/study/postgraduate-taught/applying.html": "guidance",
        "https://www.nottingham.ac.uk/pgstudy/courses/course-redirect.aspx?level=research": research,
        "https://www.nottingham.ac.uk/pgstudy/courses/course-redirect.aspx?letter=T&year=2027&level=research": letter,
    }

    catalog = NottinghamAdapter(
        minimum_expected_programmes=5
    ).parse_catalog_from_fetcher(pages.__getitem__)

    assert [(programme.id, programme.name) for programme in catalog.programmes] == [
        ("nottingham-accounting-and-finance-msc", "Accounting and Finance MSc"),
        (
            "nottingham-computer-science-artificial-intelligence",
            "Advanced Computer Science or Advanced Computer Science (Artificial Intelligence) MSc",
        ),
        (
            "nottingham-architecture-with-collaborative-practice-research-arb-riba-part-2",
            "Architecture with Collaborative Practice Research (ARB/RIBA Part 2) MArch",
        ),
        (
            "nottingham-computer-science-artificial-intelligence-2-year",
            "Computer Science or Computer Science (Artificial Intelligence) (2-year) MSc",
        ),
        ("nottingham-theology-mres", "Theology MRes"),
    ]
    assert catalog.application_opens_at is None
    assert all(not programme.windows for programme in catalog.programmes)
