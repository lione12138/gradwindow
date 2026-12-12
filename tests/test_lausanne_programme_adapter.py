import pytest

from gradwindow.programme_adapters.lausanne import (
    APPLICATION_URL,
    CATALOG_URL,
    LausanneAdapter,
)

CATALOGUE = """
<div class="accordion-question">
  <span class="accordion-btn-text">Faculté des lettres</span>
  <div class="accordion-text">
    <a href="/unil/fr/home/menuinst/etudier/masters/humanites-numeriques.html">
      Humanités numériques
    </a>
  </div>
</div>
"""


def discover(portal: str):
    pages = {CATALOG_URL: CATALOGUE, APPLICATION_URL: portal}
    return LausanneAdapter(minimum_expected_programmes=1).parse_catalog_from_fetcher(
        pages.__getitem__
    )


def test_lausanne_keeps_catalogue_and_defers_windows_when_portal_is_closed() -> None:
    portal = """
      <h3>Dépôt d’une candidature</h3>
      <p>Les inscriptions sont actuellement fermées.
         Ouverture de la prochaine période d'inscription : mi-janvier.</p>
    """
    result = discover(portal)

    assert [p.id for p in result.programmes] == [
        "lausanne-humanites-numeriques-html-master",
        "lausanne-master-admissions",
    ]
    assert not any(p.windows for p in result.programmes)
    assert result.application_opens_at is None
    assert result.diagnostics["detailUnvisitedProgrammeIds"] == [
        "lausanne-master-admissions"
    ]
    assert result.warnings[0]["reason"] == "APPLICATION_PORTAL_CLOSED"


def test_lausanne_handles_autumn_academic_year_with_close_only_guidance() -> None:
    portal = """
      <h2>Semestre d’automne 2027/2028</h2>
      <table><tr><td>Master</td><td>
        30 avril 2027 <small>28 février si visa en vue d'études</small>
      </td></tr></table>
    """
    result = discover(portal)
    windows = result.programmes[-1].windows

    assert not result.warnings
    assert result.application_opens_at is None
    assert [(w.intake, w.closes_at, w.opens_at) for w in windows] == [
        ("Fall 2027", "2027-04-30", None),
        ("Fall 2027", "2027-02-28", None),
    ]


def test_lausanne_does_not_defer_an_unrecognised_portal() -> None:
    with pytest.raises(ValueError, match="current .*intake"):
        discover("<h3>Unexpected application page</h3>")
