from __future__ import annotations

import pytest

from gradwindow.programme_adapters.base import DiscoveredCatalog
from gradwindow.programme_adapters.virginia import (
    CATALOG_URL,
    DEADLINES_URL,
    VirginiaAdapter,
)

CATALOGUE = """
  <div class="views-row">
    <a href="/graduate-degree-programs/creative-writing">Creative Writing</a>
    <span class="dp-badge">MFA</span>
  </div>
  <div class="views-row">
    <a href="/graduate-degree-programs/drama">Drama</a>
    <span class="dp-badge">MFA</span>
  </div>
  <div class="views-row">
    <a href="/graduate-degree-programs/chemistry">Chemistry</a>
    <span class="dp-badge">MS</span><span class="dp-badge">PhD</span>
  </div>
  <div class="views-row">
    <a href="/graduate-degree-programs/middle-eastern-south-asian-languages-cultures">
      Middle Eastern &amp; South Asian Languages &amp; Cultures
    </a>
    <span class="dp-badge">MA</span>
  </div>
"""

DEADLINES = """
  <p>The application portal for all degree programs opens on October 1 and closes
  for each program on the respective dates specified below. These deadlines refer
  to applications for enrollment in the fall semester of the subsequent academic year.</p>
  <h2>Master of Art</h2><h3>January 15 - May 1</h3>
  <p>The following programs accept applications through May 1, with priority review
  of applications and admission decisions beginning on January 15.</p>
  <p>Middle Eastern and South Asian Languages and Cultures</p>
  <h2>Master of Fine Arts</h2><h3>December 15</h3>
  <p>Creative Writing</p>
  <h3>January 15</h3><p>Drama (applications paused)</p>
  <h2>Master of Science</h2><h3>January 15</h3>
  <p>Chemistry</p><p>&nbsp;</p><h3>Graduate Application</h3>
"""


def _discover(deadlines: str) -> DiscoveredCatalog:
    pages = {CATALOG_URL: CATALOGUE, DEADLINES_URL: deadlines}
    return VirginiaAdapter(
        minimum_expected_programmes=4, minimum_expected_deadlines=4
    ).parse_catalog_from_fetcher(pages.__getitem__)


def test_virginia_keeps_evergreen_deadlines_as_guidance() -> None:
    catalog = _discover(DEADLINES)

    assert catalog.application_opens_at is None
    assert len(catalog.programmes) == 4
    assert all(not programme.windows for programme in catalog.programmes)
    rows = {programme.id: programme for programme in catalog.programmes}
    assert "December 15" in rows["virginia-creative-writing-mfa"].deadline_text
    assert "January 15" in rows["virginia-chemistry-ms"].deadline_text
    assert "May 1" in next(
        row.deadline_text for row in catalog.programmes if row.degree_type == "MA"
    )
    assert "paused" in rows["virginia-drama-mfa"].deadline_text
    assert all(
        programme.application_url == "https://applycentral.virginia.edu/apply/"
        for programme in catalog.programmes
    )


def test_virginia_uses_the_explicit_cycle_and_full_deadline_labels() -> None:
    catalog = _discover(
        DEADLINES.replace("subsequent academic year.", "2026–2027 application cycle.")
    )

    assert catalog.application_opens_at == "2026-10-01"
    assert {
        (row.degree_type, window.intake, window.closes_at, window.source_url)
        for row in catalog.programmes
        for window in row.windows
    } == {
        ("MFA", "Fall 2027", "2026-12-15", DEADLINES_URL),
        ("MS", "Fall 2027", "2027-01-15", DEADLINES_URL),
        ("MA", "Fall 2027", "2027-05-01", DEADLINES_URL),
    }


def test_virginia_rejects_an_incomplete_deadline_table() -> None:
    with pytest.raises(ValueError, match="deadline table is incomplete"):
        _discover(DEADLINES.replace("<p>Chemistry</p>", ""))
