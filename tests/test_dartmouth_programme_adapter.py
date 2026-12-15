import pytest

from gradwindow.programme_adapters import dartmouth

GEISEL_URL = "https://geiselmed.dartmouth.edu/admissions-info/"
GEISEL_ADMISSIONS = "https://healthsciences.dartmouth.edu/education/admissions"
GEISEL_DEGREES = "https://healthsciences.dartmouth.edu/education/degree-programs"
GEISEL_MASTERS = {
    "Epidemiology": "epidemiology/program-overview",
    "Healthcare Research": "healthcare-research/masters-degrees-in-healthcare-research",
    "Health Data Science": "health-data-science/compare",
    "Implementation Science": "implementation-science/program-overview",
    "Medical Informatics": "medical-informatics/program-overview",
}

GUARINI = """
<h2>Master of Fine Arts</h2>
<div><a href="/sonic">Sonic Practice</a></div>
<h2>Master's Programs (MS and MA)</h2>
<div><ul>
  <li><a href="/chemistry">Chemistry</a>&nbsp;4+1 program</li>
  <li><a href="/computer">Computer Science</a></li>
  <li><a href="/liberal-arts">Liberal Studies</a></li>
  <li><a href="/physics">Physics and Astronomy</a></li>
  <li><a href="/earth-sciences">Earth Sciences</a></li>
  <li><a href="/math">Mathematics</a></li>
  <li><a href="/engineering">Engineering Sciences</a></li>
</ul></div>
<h2>Professional Degrees</h2>
<div><a href="/energy">Master of Energy Transition (MET)</a></div>
<h2>Doctoral Programs (PhD)</h2>
<div><a href="/bio">Biological Sciences</a></div>
"""


def _pages(omit_geisel: str = "") -> dict[str, str]:
    geisel_rows = "".join(
        f'<li><a href="{GEISEL_DEGREES}/master-science-{path}">'
        f"MS in {name} (On-Campus or Online)</a></li>"
        for name, path in GEISEL_MASTERS.items()
        if name != omit_geisel
    )
    geisel_menu = f"""
    <ul><li>
      <a href="{GEISEL_ADMISSIONS}">Health Sciences Masters Programs</a>
      <ul>
        {geisel_rows}
        <li><a href="{GEISEL_DEGREES}/public-health">Master of Public Health</a></li>
        <li><a href="{GEISEL_DEGREES}/new-degree">MS in New Degree</a></li>
      </ul>
    </li></ul>
    """
    return {
        dartmouth.CATALOG_URL: GUARINI,
        dartmouth.APPLICATION_URL: (
            "<h1>Applying to Dartmouth</h1><p>Application requirements vary by program.</p>"
        ),
        GEISEL_URL: geisel_menu * 2
        + '<h2>Health Sciences Masters Programs</h2><ul><li><a href="https://tdi.dartmouth.edu/old">Master of Science in Health Data Science</a></li></ul>',
    }


def test_dartmouth_recombines_current_guarini_and_geisel_catalogues() -> None:
    catalog = dartmouth.DartmouthAdapter().parse_catalog_from_fetcher(
        _pages().__getitem__
    )
    programmes = {programme.id: programme for programme in catalog.programmes}
    assert len(programmes) == 14
    assert catalog.application_opens_at is None
    assert all(not programme.windows for programme in programmes.values())

    for name, path in GEISEL_MASTERS.items():
        programme = programmes[f"dartmouth-{name.lower().replace(' ', '-')}-ms"]
        assert programme.name == name
        assert programme.degree_type == "MS"
        assert programme.source_url == f"{GEISEL_DEGREES}/master-science-{path}"
        assert programme.application_url == GEISEL_ADMISSIONS
    assert (
        programmes["dartmouth-chemistry-master"].admission_route == "restricted-master"
    )
    assert programmes["dartmouth-sonic-practice-mfa"].application_url == (
        dartmouth.APPLICATION_URL
    )
    assert "dartmouth-new-degree-ms" not in programmes
    assert "dartmouth-biological-sciences-master" not in programmes


def test_dartmouth_retains_the_catalogue_guard() -> None:
    with pytest.raises(
        ValueError, match=r"13 master's programmes; expected at least 14"
    ):
        dartmouth.DartmouthAdapter().parse_catalog_from_fetcher(
            _pages(omit_geisel="Epidemiology").__getitem__
        )
