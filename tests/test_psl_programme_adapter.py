from __future__ import annotations

import re

import pytest

from gradwindow.models import SLUG_PATTERN
from gradwindow.programme_adapters.psl import (
    APPLICATION_URL,
    CATALOG_URL,
    PSLAdapter,
)

COMPUTER_SCIENCE_URL = "https://psl.eu/formation/master-informatique"
SUSTAINABILITY_URL = "https://psl.eu/formation/master-science-de-la-durabilite"
MINES_URL = "https://psl.eu/formation/cycle-ingenieur-civil-mines-paris-psl"

CATALOG_PAGE_0 = """
<html><body>
  <a class="formation_row" href="/formation/master-informatique">
    <h2>Master Informatique</h2>
  </a>
  <a class="formation_row" href="/formation/master-science-de-la-durabilite">
    <h2>Master Science de la durabilité</h2>
  </a>
  <nav class="pager-nav"><a rel="last" href="?field_niveau%5B30%5D=30&page=1">
    Dernière page
  </a></nav>
</body></html>
"""

CATALOG_PAGE_1 = """
<html><body>
  <a class="formation_row" href="/formation/cycle-ingenieur-civil-mines-paris-psl">
    <h2>Cycle ingénieur civil MINES Paris - PSL</h2>
  </a>
</body></html>
"""


def _detail(
    title: str,
    admission_html: str,
    *operators: tuple[str, str],
) -> str:
    logos = "".join(
        f'<a class="etablissement_element" href="{href}"><img alt="{alt}"></a>'
        for href, alt in operators
    )
    return f"""
    <html><body><h1>{title}</h1>
      <div class="info_bl"><h3>Établissement PSL opérateur</h3>
        <div class="bloc_logos">{logos}</div>
      </div>
      <div class="field--item"><h3>Admissions</h3>
        {admission_html}
        <h3>Frais de scolarité</h3><p>Informations complémentaires.</p>
      </div>
    </body></html>
    """


DETAILS = {
    COMPUTER_SCIENCE_URL: _detail(
        "Informatique",
        "<p>Dépôt des candidatures du 17 février au 16 mars 2026.</p>",
        ("/dauphine-psl", "Logo Paris-Dauphine"),
        ("/ecole-normale-superieure-psl", "Logo ENS PSL"),
    ),
    SUSTAINABILITY_URL: _detail(
        "Science de la durabilité",
        "<p>Calendrier 2027 : session 1 du 15 janvier au 24 février 2027 ; "
        "session 2 du 18 mai au 22 juin 2027.</p>",
        ("/ecole-normale-superieure-psl", "Logo ENS PSL"),
    ),
    MINES_URL: _detail(
        "Cycle ingénieur civil MINES Paris - PSL",
        "<p>Le calendrier de la prochaine campagne sera publié ultérieurement.</p>",
        ("/universite/nos-etablissements/mines-paris-psl", "Logo Mines Paris PSL"),
    ),
}


def _fetcher(url: str) -> str:
    if url == CATALOG_URL:
        return CATALOG_PAGE_0
    if url == f"{CATALOG_URL}&page=1":
        return CATALOG_PAGE_1
    if url in DETAILS:
        return DETAILS[url]
    raise AssertionError(url)


def test_psl_adapter_discovers_paginated_master_and_grade_catalogue() -> None:
    catalog = PSLAdapter(
        minimum_expected_programmes=3,
        workers=2,
    ).parse_catalog_from_fetcher(_fetcher)

    assert catalog.application_opens_at is None
    assert [programme.id for programme in catalog.programmes] == [
        "psl-computer-science-master",
        "psl-cycle-ingenieur-civil-mines-paris-psl",
        "psl-master-science-de-la-durabilite",
    ]
    assert len(catalog.programmes) == 3


def test_psl_adapter_preserves_existing_computer_science_identity() -> None:
    catalog = PSLAdapter(
        minimum_expected_programmes=3,
        workers=2,
    ).parse_catalog_from_fetcher(_fetcher)
    programme = next(
        item for item in catalog.programmes if item.id == "psl-computer-science-master"
    )

    assert programme.name == "Master Informatique"
    assert programme.degree_type == "Master"
    assert programme.faculty == "Dauphine-PSL, ENS-PSL and MINES Paris-PSL"
    assert programme.application_url == "https://www.monmaster.gouv.fr/"


def test_psl_adapter_parses_exact_2027_application_sessions() -> None:
    catalog = PSLAdapter(
        minimum_expected_programmes=3,
        workers=2,
    ).parse_catalog_from_fetcher(_fetcher)
    programme = next(item for item in catalog.programmes if "durabilite" in item.id)

    assert [
        (window.round, window.opens_at, window.closes_at)
        for window in programme.windows
    ] == [
        ("Fall 2027 session 1", "2027-01-15", "2027-02-24"),
        ("Fall 2027 session 2", "2027-05-18", "2027-06-22"),
    ]
    assert all(window.applicant_categories == ["all"] for window in programme.windows)
    assert all(window.source_url == SUSTAINABILITY_URL for window in programme.windows)
    assert programme.parse_status == "parsed"


def test_psl_adapter_filters_stale_application_cycles() -> None:
    catalog = PSLAdapter(
        minimum_expected_programmes=3,
        workers=2,
    ).parse_catalog_from_fetcher(_fetcher)
    programme = next(
        item for item in catalog.programmes if item.id == "psl-computer-science-master"
    )

    assert programme.windows == []
    assert programme.parse_status == "no-deadline"
    assert "16 mars 2026" in programme.deadline_text


def test_psl_adapter_labels_master_grade_programmes_separately() -> None:
    catalog = PSLAdapter(
        minimum_expected_programmes=3,
        workers=2,
    ).parse_catalog_from_fetcher(_fetcher)
    programme = next(
        item for item in catalog.programmes if "cycle-ingenieur" in item.id
    )

    assert programme.degree_type == "Grade de master"
    assert programme.name == "Cycle ingénieur civil MINES Paris - PSL"
    assert programme.faculty == "Mines Paris PSL"
    assert programme.application_url == APPLICATION_URL


def test_psl_adapter_rejects_a_truncated_catalogue() -> None:
    with pytest.raises(ValueError, match="expected at least 4"):
        PSLAdapter(
            minimum_expected_programmes=4,
            workers=2,
        ).parse_catalog_from_fetcher(_fetcher)


def test_psl_adapter_retries_a_transient_detail_failure() -> None:
    attempts = 0

    def fetcher(url: str) -> str:
        nonlocal attempts
        if url == SUSTAINABILITY_URL:
            attempts += 1
            if attempts == 1:
                raise RuntimeError("temporary disconnect")
        return _fetcher(url)

    catalog = PSLAdapter(
        minimum_expected_programmes=3,
        workers=2,
    ).parse_catalog_from_fetcher(fetcher)

    assert len(catalog.programmes) == 3
    assert attempts == 2


def test_psl_adapter_propagates_a_persistent_detail_failure() -> None:
    def fetcher(url: str) -> str:
        if url == SUSTAINABILITY_URL:
            raise RuntimeError("still unavailable")
        return _fetcher(url)

    with pytest.raises(RuntimeError, match="still unavailable"):
        PSLAdapter(
            minimum_expected_programmes=3,
            workers=2,
        ).parse_catalog_from_fetcher(fetcher)


def _card(slug: str, title: str, level: str = "Master") -> str:
    return f"""
        <div class="crd__content">
          <p class="crd--formation__level">{level}</p>
          <h2><a href="/formation/choisir-une-formation/master/{slug}/">{title}</a></h2>
          <p class="crd--formation__registration-institution">Dauphine – PSL</p>
        </div>"""


def _portal(names: str, dates: str, href: str) -> str:
    return f"""
        <div class="wp-block-blockparty-accordion-item">
          <p>Masters PSL concernés</p><ul>{names}</ul>
          <p>Dates de candidature<br>{dates}</p>
          <p>Plateforme de candidature<br><a href="{href}">Site</a></p>
        </div>"""


def test_psl_current_portals_respect_m1_scope_and_detail_exceptions() -> None:
    physics = "https://www.psl.eu/formation/choisir-une-formation/master/physique/"
    pages = {
        CATALOG_URL: _card("informatique", "Informatique")
        + _card("licence", "Licence", "Licence")
        + '<a href="?_pagination=3">3</a>',
        f"{CATALOG_URL}&_pagination=2": _card("physique", "Physique")
        + _card("marketing-strategie", "Marketing & stratégie"),
        f"{CATALOG_URL}&_pagination=3": "Aucun résultat trouvé.",
        APPLICATION_URL: _portal(
            "<li>Informatique</li>",
            "8 février au 23 mars 2027",
            "https://www.monmaster.gouv.fr/",
        )
        + _portal(
            "<li>Physique</li>",
            "14 janvier au 24 février 2027",
            "https://espacecandidature.psl.eu/",
        )
        + _portal(
            "<li>Marketing et stratégie</li>",
            "14 janvier au 24 février 2026",
            "https://dauphine.psl.eu/",
        ),
        physics: """<main>Candidatures M1 : 26 novembre 2026 au 21 janvier 2027
            Candidatures M2 : du 1 février au 29 avril 2027
            Entretiens : du 1 juin au 15 juin 2027</main>""",
    }
    result = PSLAdapter(minimum_expected_programmes=3).parse_catalog_from_fetcher(
        pages.__getitem__
    )
    cs, marketing, phys = result.programmes
    assert cs.id == "psl-computer-science-master"
    assert cs.windows[0].applicant_categories == ["mon-master-eligible"]
    assert cs.windows[0].source_url == APPLICATION_URL
    assert cs.windows[0].opens_at == "2027-02-08"
    assert marketing.id == "psl-master-marketing-et-strategie"
    assert marketing.windows == []
    assert [(w.opens_at, w.closes_at) for w in phys.windows] == [
        ("2026-11-26", "2027-01-21"),
        ("2027-02-01", "2027-04-29"),
    ]
    assert all(w.source_url == physics for w in phys.windows)


def test_psl_joint_session_respects_scope_and_does_not_reuse_fast_track() -> None:
    energy = "https://www.psl.eu/formation/choisir-une-formation/master/energie/"
    pages = {
        CATALOG_URL: _card("energie", "Énergie") + _card("journalisme", "Journalisme"),
        APPLICATION_URL: _portal(
            "<li>Energie</li><li>Journalisme (Concours IPJ – Procédure spécifique)</li>",
            "14 janvier au 24 février 2027",
            "https://espacecandidature.psl.eu/",
        ),
        energy: """<main>Candidature Master (M1 et M2) | Session #1 Fast track
        Dates de candidature : du 14 octobre au 26 novembre 2026
        Candidature Master (M1 et M2) | Session #2
        Dates de candidature : du 14 janvier au 24 février 2027</main>""",
    }
    result = PSLAdapter(minimum_expected_programmes=2).parse_catalog_from_fetcher(
        pages.__getitem__
    )
    programme, journalism = result.programmes
    assert [w.round for w in programme.windows] == [
        "Fall 2027 M1 session 2",
        "Fall 2027 M2 session 2",
    ]
    assert all(w.source_url == energy for w in programme.windows)
    assert journalism.windows == []


@pytest.mark.parametrize("suffix", ["deuxieme", "deuxi%C3%A8me", "deuxième"])
def test_psl_architecture_id_normalizes_encoded_accents(suffix: str) -> None:
    pages = {
        CATALOG_URL: _card(
            f"diplome-detat-darchitecte-{suffix}-cycle",
            "Diplôme d’Etat d’architecte (deuxième cycle)",
        )
        + _card("informatique", "Informatique"),
        APPLICATION_URL: _portal(
            "<li>Informatique</li>",
            "8 février au 23 mars 2027",
            "https://www.monmaster.gouv.fr/",
        ),
    }
    result = PSLAdapter(minimum_expected_programmes=2).parse_catalog_from_fetcher(
        pages.__getitem__
    )
    assert all(re.fullmatch(SLUG_PATTERN, p.id) for p in result.programmes)
    cs, architecture = result.programmes
    assert cs.id == "psl-computer-science-master"
    assert architecture.id == "psl-diplome-detat-darchitecte-deuxieme-cycle"
    assert f"{suffix}-cycle/" in architecture.source_url
