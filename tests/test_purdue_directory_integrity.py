import pytest

from gradwindow.programme_adapters.purdue import (
    APPLICATION_URL,
    CATALOG_URL,
    PurdueAdapter,
)

CONSUMER_SOURCE = (
    "https://hhs.purdue.edu/graduate-programs/consumer-science-graduate-program/"
)
PHARMACY_SOURCE = (
    "https://www.phpr.purdue.edu/fellowships/community-practice-research/"
    "community-practice-research-fellowshipms-health-services-outcomes-and-policy"
)
CONSUMER_HTML = """
<h1>Consumer Science Graduate Program</h1>
<strong>Beginning in Fall 2027, Consumer Science will become a concentration
within the Hospitality &amp; Tourism Management Major. To apply to the
Consumer Science program, please apply to Hospitality and Tourism Management
and be sure that your Academic Statement of Purpose states that you are
pursuing Consumer Science.</strong>
<h2>Master of Science Program</h2>
"""
PHARMACY_HTML = """
<h1>Community Practice Research Fellowship/M.S. in Health Services, Outcomes, and Policy</h1>
<h2>Program Details</h2>
<ul><li>Completion of M.S. in Health Services, Outcomes, and Policy</li></ul>
<h2>Eligibility</h2>
<p>Candidates are expected to be licensed or eligible for pharmacist licensure
in the state of Indiana. Candidates must have also completed a PGY1
community-based pharmacy residency or have at least one year of experience as a
pharmacist, preferably in a community pharmacy.</p>
<h2>Application Process</h2>
<p>Application materials should be submitted by January 15th.</p>
"""
HOSPITALITY_CARD = """
<div class="program-card" data-category="masters west-lafayette">
  <h2>Hospitality and Tourism Management</h2>
  <div class="degree_level-label">Masters</div>
  <a href="https://www.purdue.edu/academics/ogsps/admissions/gradrequirements/westlafayette/hospitality-and-tourism-management/">
    Admission Requirements
  </a>
</div>
"""


def test_incomplete_master_card_is_not_silently_dropped():
    html = """<div class="program-card" data-category="masters west-lafayette">
    <h2>Art</h2><div class="degree_level-label">Masters</div></div>"""
    with pytest.raises(ValueError, match="missing title or admissions URL"):
        PurdueAdapter().extract_entries(html)


def test_duplicate_cards_do_not_inflate_programme_count():
    card = """<div class="program-card" data-category="masters west-lafayette">
    <h2>Biomedical Engineering</h2><div class="degree_level-label">Masters</div>
    <a href="https://www.purdue.edu/academics/ogsps/admissions/gradrequirements/westlafayette/biomedical-engineering/">Admission Requirements</a></div>"""
    adapter = PurdueAdapter()
    adapter.minimum_expected_programmes = 2
    with pytest.raises(ValueError, match="contained 1"):
        adapter.parse_catalog(card + card)


def test_missing_directory_rows_use_official_scope_specific_sources():
    adapter = PurdueAdapter()
    adapter.minimum_expected_programmes = 3
    pages = {
        CATALOG_URL: HOSPITALITY_CARD,
        APPLICATION_URL: "",
        CONSUMER_SOURCE: CONSUMER_HTML,
        PHARMACY_SOURCE: PHARMACY_HTML,
    }
    programmes = {
        item.id: item
        for item in adapter.parse_catalog_from_fetcher(pages.__getitem__).programmes
    }
    assert set(programmes) == {
        "purdue-consumer-science-master",
        "purdue-health-services-outcomes-and-policy-master",
        "purdue-hospitality-and-tourism-management-master",
    }
    consumer = programmes["purdue-consumer-science-master"]
    assert consumer.source_url == CONSUMER_SOURCE
    assert "Fall 2027" in consumer.deadline_text
    assert "Hospitality and Tourism Management" in consumer.deadline_text
    pharmacy = programmes["purdue-health-services-outcomes-and-policy-master"]
    assert pharmacy.source_url == PHARMACY_SOURCE
    assert pharmacy.application_url == PHARMACY_SOURCE
    assert pharmacy.admission_route == "restricted-master"
    assert all(not item.windows for item in programmes.values())


def test_doctoral_pharmacy_page_cannot_replace_the_restricted_masters_route():
    adapter = PurdueAdapter()
    adapter.minimum_expected_programmes = 3
    pages = {
        CATALOG_URL: HOSPITALITY_CARD,
        APPLICATION_URL: "",
        CONSUMER_SOURCE: CONSUMER_HTML,
        PHARMACY_SOURCE: "<h1>PhD in Health Services, Outcomes, and Policy</h1>",
    }
    with pytest.raises(ValueError, match="contained 2 master's programmes"):
        adapter.parse_catalog_from_fetcher(pages.__getitem__)
