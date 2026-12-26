from __future__ import annotations

import json

import pytest

from gradwindow.programme_adapters.grenoble_alpes import (
    MON_MASTER_NOTICE_URL,
    GrenobleAlpesAdapter,
)
from gradwindow.programme_adapters.mainz import MainzAdapter
from gradwindow.programme_adapters.uestc import EXPECTED_GUIDE_SHA256, UESTCAdapter
from gradwindow.programme_adapters.umass_amherst import (
    ADMISSIONS_POLICY_URL,
    UMassAmherstAdapter,
)


def test_uestc_uses_only_visually_verified_masters_and_exact_shared_window() -> None:
    adapter = UESTCAdapter(
        minimum_expected_programmes=15,
        maximum_expected_programmes=15,
        guide_hash_fetcher=lambda _url: EXPECTED_GUIDE_SHA256,
    )

    catalog = adapter.parse_catalog_from_fetcher(lambda _url: "")
    rows = catalog.programmes

    catalogue_rows = [row for row in rows if not row.windows]
    assert len(catalogue_rows) == 15
    assert "Electronic Science and Technology" in {row.name for row in catalogue_rows}
    assert {"Business Administration", "Management Science and Engineering"}.isdisjoint(
        row.name for row in catalogue_rows
    )
    assert EXPECTED_GUIDE_SHA256 == (
        "4fe8ce509735555097d7d9caeb8972fe4c2652bbbd9b764fe16b5a53644c2cd1"
    )
    assert all(row.evidence_document_hash == EXPECTED_GUIDE_SHA256 for row in rows)
    [group] = [row for row in rows if row.windows]
    assert adapter.known_programme_window_scope_type == "programme-group"
    assert group.id == adapter.known_programme_window_scope_id
    [window] = group.windows
    assert window.intake == adapter.intake == "Autumn 2027"
    assert window.applicant_categories == ["international-students"]
    assert window.opens_at_basis == "official"
    assert window.opens_at == catalog.application_opens_at == "2026-12-01"
    assert window.closes_at == "2027-03-01"
    assert window.source_url == adapter.catalog_url
    assert "December 1st, 2026" in window.opening_evidence
    assert "March 1st, 2027" in window.closing_evidence


@pytest.mark.parametrize(
    "guide_hash",
    ["cd4ea8f64f11474c569dcd6dd9a38960ccbc8fe9ae4a606ec59d066396418d70", "0" * 64],
)
def test_uestc_rejects_previous_and_unreviewed_brochures(guide_hash: str) -> None:
    adapter = UESTCAdapter(guide_hash_fetcher=lambda _url: guide_hash)
    with pytest.raises(ValueError, match="fresh review"):
        adapter.parse_catalog_from_fetcher(lambda _url: "")


def test_mainz_reads_master_api_records_and_exact_summer_routes() -> None:
    payload = [
        {
            "id": "m1",
            "fieldOfStudy": "Data Science",
            "degree": "Master of Science",
            "zulassungsv_link": "https://www.studium.uni-mainz.de/data-science/",
            "faechergruppen": "Science",
            "zulassungsmodus": "O",
            "zulassungssemester": "Sommer- und Wintersemester",
        },
        {
            "id": "m2",
            "fieldOfStudy": "Law",
            "degree": "Master of Laws",
            "zulassungsv_link": "https://www.studium.uni-mainz.de/law/",
            "faechergruppen": "Law",
            "zulassungsmodus": "X",
            "zulassungssemester": "nur Sommersemester",
        },
        {
            "id": "b1",
            "fieldOfStudy": "History",
            "degree": "Bachelor of Arts",
            "zulassungsv_link": "https://www.studium.uni-mainz.de/history/",
            "faechergruppen": "Humanities",
            "zulassungsmodus": "O",
            "zulassungssemester": "Wintersemester",
        },
    ]
    dates = """
      <p>the application periods for master's degree programs change on a
      one-time basis for the summer semester 2027:</p>
      <p>Master's degree programs with restricted admission (including those
      with an aptitude test / interview): November 09, 2026 to December 04, 2026</p>
      <p>Master's degree programs without admission restrictions:
      November 09, 2026 to March 01, 2027</p>
    """

    def fetcher(url: str) -> str:
        if "wp-json" not in url:
            assert url == "https://www.studium.uni-mainz.de/en/your-application/master/"
        return json.dumps(payload) if "wp-json" in url else dates

    rows = (
        MainzAdapter(minimum_expected_programmes=2, maximum_expected_programmes=2)
        .parse_catalog_from_fetcher(fetcher)
        .programmes
    )

    assert {row.name for row in rows if not row.windows} == {"Data Science", "Law"}
    groups = [row for row in rows if row.windows]
    assert all(
        row.application_url.endswith("/your-application/master/") for row in rows
    )
    assert all(
        row.windows[0].source_url.endswith("/your-application/master/")
        for row in groups
    )
    assert [(row.windows[0].opens_at, row.windows[0].closes_at) for row in groups] == [
        ("2026-11-09", "2026-12-04"),
        ("2026-11-09", "2027-03-01"),
    ]


def test_umass_reads_only_official_bulletin_master_fields() -> None:
    html = """
      <div class="printcontent">
        <h2>Major Fields Leading to the Degree of Doctor of Philosophy</h2>
        <p><a href="?topicgroupid=1">Astronomy</a></p>
        <h2>Major Fields in which Courses Are Offered Leading to the Master’s Degree</h2>
        <p>
          <a href="?topicgroupid=2">Accounting</a>
          <a href="?topicgroupid=3">Art Education</a>
        </p>
      </div>
    """

    rows = (
        UMassAmherstAdapter(minimum_expected_programmes=2)
        .parse_catalog(html)
        .programmes
    )

    assert [(row.name, row.degree_type) for row in rows] == [
        ("Accounting", "Master"),
        ("Art Education", "Master"),
    ]


def test_umass_requires_official_programme_specific_deadline_guidance() -> None:
    html = """
      <div class="printcontent">
        <h2>Major Fields in which Courses Are Offered Leading to the Master’s Degree</h2>
        <p><a href="?topicgroupid=2">Accounting</a></p>
      </div>
    """
    guidance = """
      <p>The deadline for the summer/fall entrance cycle, varies by program.</p>
      <p>Refer to the Academics page for specific deadlines.</p>
    """
    adapter = UMassAmherstAdapter(
        minimum_expected_programmes=1, maximum_expected_programmes=4
    )

    rows = adapter.parse_catalog_from_fetcher(
        lambda url: guidance if url == ADMISSIONS_POLICY_URL else html
    ).programmes

    assert [(row.name, row.degree_type) for row in rows] == [("Accounting", "Master")]


_UGA_CATALOGUE = """
  <a href="/fr/offre-de-formation/master-XB/master-arts-lettres-et-civilisations-IBC5U816.html">
    Master Arts, lettres et civilisations</a>
  <a href="/fr/offre-de-formation/master-XB/master-langues-etrangeres-appliquees-lea-IBC9TA4H.html">
    Master Langues étrangères appliquées (LEA)</a>
  <a href="/fr/offre-de-formation/master-XB/master-arts-IBC5U816/parcours-PAR1.html">
    Master parcours</a>
  <a href="https://other.example/fr/offre-de-formation/master-XB/master-other.html">
    Master Other</a>
"""
_UGA_ROUTES = """
  Vous souhaitez candidater en master
  En première année Mon Master ou Portail pour les études en France (PEF)
  En deuxième année eCandidat ou PEF
"""
_UGA_DATES = """
  <h3>Calendrier des candidatures 2027</h3>
  <ul>
    <li>1er février 2027 : création du compte candidat</li>
    <li><strong>Du 8 février au 23 mars 2027 :&nbsp;</strong>dépôt des candidatures</li>
    <li>Du 3 au 14 juin 2027 - Phase d’admission principale</li>
    <li><strong>Du 17 juin au 15 juillet 2027 - Phase complémentaire :</strong>
      <ul>
        <li>Dépôt de nouvelles candidatures et classement par le candidat de ses candidatures
          (anciennes comme nouvelles) par ordre de préférence : du 17 au 23 juin</li>
        <li>Admission complémentaire : du 9 au 15 juillet</li>
      </ul>
    </li>
  </ul>
  <h3>Comment candidater en 1<sup>re</sup> année de master ?</h3>
  La plateforme nationale monmaster.gouv.fr
"""


def test_grenoble_separates_eligible_m1_submissions_from_master_mentions() -> None:
    adapter = GrenobleAlpesAdapter(minimum_expected_programmes=2)
    pages = {
        adapter.catalog_url: _UGA_CATALOGUE,
        adapter.application_url: _UGA_ROUTES,
        MON_MASTER_NOTICE_URL: _UGA_DATES,
    }
    rows = adapter.parse_catalog_from_fetcher(pages.__getitem__).programmes
    first, second, route = rows
    assert first.id == "grenoble-alpes-arts-lettres-et-civilisations-master"
    assert second.id == "grenoble-alpes-langues-etrangeres-appliquees-master"
    assert second.name == "Langues étrangères appliquées (LEA)"
    assert not first.windows and not second.windows
    assert route.id == "grenoble-alpes-mon-master-admissions"
    assert route.application_url == "https://monmaster.gouv.fr/"
    assert [(w.opens_at, w.closes_at) for w in route.windows] == [
        ("2027-02-08", "2027-03-23"),
        ("2027-06-17", "2027-06-23"),
    ]
    assert all(w.intake == "Autumn 2027" for w in route.windows)
    assert all(w.applicant_categories == ["mon-master-eligible"] for w in route.windows)
    assert all(w.source_url == MON_MASTER_NOTICE_URL for w in route.windows)
    assert all(w.opens_at_basis == "official" for w in route.windows)


def test_grenoble_never_uses_admissions_or_cross_cycle_dates() -> None:
    adapter = GrenobleAlpesAdapter(minimum_expected_programmes=2)
    pages = {adapter.catalog_url: _UGA_CATALOGUE, adapter.application_url: _UGA_ROUTES}
    pages[MON_MASTER_NOTICE_URL] = _UGA_DATES.replace("du 17 au 23 juin", "en juin")
    rows = adapter.parse_catalog_from_fetcher(pages.__getitem__).programmes
    assert [w.closes_at for row in rows for w in row.windows] == ["2027-03-23"]
    pages[MON_MASTER_NOTICE_URL] = _UGA_DATES.replace("23 mars 2027", "23 mars 2026")
    with pytest.raises(ValueError, match="Mon Master"):
        adapter.parse_catalog_from_fetcher(pages.__getitem__)
    pages[MON_MASTER_NOTICE_URL] = _UGA_DATES
    pages[adapter.application_url] = "En deuxième année Mon Master"
    with pytest.raises(ValueError, match="routing"):
        adapter.parse_catalog_from_fetcher(pages.__getitem__)
