from __future__ import annotations

import pytest

from gradwindow.programme_adapters.base import ParserZeroResultError
from gradwindow.programme_adapters.uq import CATALOG_URL, UQAdapter

FINDER_HTML = """
<html><body>
  <p>1 - 1 of 1 results</p>
  <article><a href="/study-options/programs/master-information-technology-5581">
    Information Technology</a><span>MASTER OF</span></article>
</body></html>
"""

DETAIL_HTML = """
<html><body>
  <h1>Master of Information Technology - 2027</h1>
  <section data-student-type="international">
    <h3>Important dates</h3>
    <p>The closing date for this program is:</p>
    <ul>
      <li>To commence study in semester 2 - May 31 of the year of commencement.</li>
      <li>To commence study in semester 1 - November 30 of the previous year.</li>
    </ul>
  </section>
  <section data-student-type="domestic">
    <h3>Important dates</h3>
    <p>The closing date for this program is:</p>
    <ul>
      <li>To commence study in Semester 1 - January 31 of the year of commencement.</li>
      <li>To commence study in Semester 2 - June 30 of the year of commencement.</li>
    </ul>
  </section>
</body></html>
"""


def test_uq_adapter_discovers_2027_master_programmes_from_degree_finder() -> None:
    fetched = []

    def fetcher(url: str) -> str:
        fetched.append(url)
        assert not url.endswith(".xml")
        if url == CATALOG_URL:
            return FINDER_HTML
        return DETAIL_HTML

    adapter = UQAdapter(
        minimum_expected_programmes=1,
        detail_workers=1,
        detail_fetcher=fetcher,
    )

    catalog = adapter.parse_catalog_from_fetcher(fetcher)

    assert catalog.application_opens_at is None
    assert [item.id for item in catalog.programmes] == [
        "uq-information-technology-master-5581"
    ]
    programme = catalog.programmes[0]
    assert programme.name == "Master of Information Technology"
    assert programme.parse_status == "incomplete"
    assert [
        (w.round, w.closes_at, w.applicant_categories, w.opens_at)
        for w in programme.windows
    ] == [
        ("Semester 2", "2027-05-31", ["international-students"], None),
        ("Semester 1", "2026-11-30", ["international-students"], None),
        ("Semester 1", "2027-01-31", ["domestic-students"], None),
        ("Semester 2", "2027-06-30", ["domestic-students"], None),
    ]
    assert fetched == [
        CATALOG_URL,
        "https://study.uq.edu.au/study-options/programs/"
        "master-information-technology-5581?year=2027",
    ]


def _detail(html: str):
    adapter = UQAdapter(
        minimum_expected_programmes=1, detail_workers=1, detail_fetcher=lambda url: html
    )
    return adapter.parse_catalog_from_fetcher(lambda url: FINDER_HTML).programmes[0]


def test_uq_each_observation_quotes_only_its_semester_and_applicant_section():
    html = DETAIL_HTML.replace(" - 2027", "").replace(
        "</body>",
        '<script data-drupal-selector="drupal-settings-json" type="application/json">'
        '{"path":{"currentQuery":{"studentType":"international","year":"2027"}}}'
        "</script></body>",
    )
    programme = _detail(html)
    assert len(programme.windows) == 4
    for window, line in zip(
        programme.windows,
        [
            "To commence study in semester 2 - May 31 of the year of commencement.",
            "To commence study in semester 1 - November 30 of the previous year.",
            "To commence study in Semester 1 - January 31 of the year of commencement.",
            "To commence study in Semester 2 - June 30 of the year of commencement.",
        ],
        strict=True,
    ):
        proof = window.deadline_evidence
        assert proof is not None
        assert proof.basis == "relative-year"
        assert proof.source_url == programme.source_url
        assert proof.excerpt == line
        assert proof.date_text == line.split(" - ")[1].rstrip(".")
        assert window.opens_at is None
        assert window.opens_at_basis == "missing"


@pytest.mark.parametrize("category", ["", "unknown", "postgraduate"])
def test_uq_unknown_applicant_section_is_not_domestic(category):
    programme = _detail(DETAIL_HTML.replace('="international"', f'="{category}"'))
    assert len(programme.windows) == 2
    assert all(
        w.applicant_categories == ["domestic-students"] for w in programme.windows
    )
    assert "November 30" not in programme.deadline_text


@pytest.mark.parametrize("year", ["2026", ""])
def test_uq_requires_consistent_entry_year_without_relying_on_url(year):
    html = DETAIL_HTML.replace("2027", year)
    if year:
        html += (
            '<script data-drupal-selector="drupal-settings-json" type="application/json">'
            '{"path":{"currentQuery":{"year":"2027"}}}</script>'
        )
    with pytest.raises(ParserZeroResultError, match="UQ detail retrieval failed"):
        _detail(html)


def test_uq_checks_the_matching_student_tabs_actual_intake_year_and_semester():
    html = DETAIL_HTML.replace(
        "</body>",
        """
        <a href="#local" data-tab-student-type="domestic">Domestic</a>
        <a href="#visiting" data-tab-student-type="international">International</a>
        <div id="local"><dl><dt>Start Semester</dt>
          <dd>Semester 1 (22 Feb, 2027), Semester 2 (26 Jul, 2027)</dd>
        </dl></div>
        <div id="visiting"><dl><dt>Start Semester</dt>
          <dd>Semester 1 (22 Feb, 2027), Semester 2 (26 Jul, 2026)</dd>
        </dl></div>
        </body>""",
    )
    assert [(w.applicant_categories[0], w.round) for w in _detail(html).windows] == [
        ("international-students", "Semester 1"),
        ("domestic-students", "Semester 1"),
        ("domestic-students", "Semester 2"),
    ]


def test_uq_rejects_ambiguous_tracks_and_does_not_carry_over_another_list_item():
    html = DETAIL_HTML.replace(
        "To commence study in semester 2 - May 31 of the year of commencement.",
        "To commence study in semester 2 - May 31 of the year of commencement "
        "(field A); June 30 of the year of commencement (field B).",
    ).replace(
        "To commence study in semester 1 - November 30",
        "To commence study in semester 1 - </li><li>November 30",
    )
    programme = _detail(html)
    assert len(programme.windows) == 2
    assert all(
        w.applicant_categories == ["domestic-students"] for w in programme.windows
    )
