import json

import pytest

from gradwindow.http_client import FetchFailure
from gradwindow.programme_adapters.uva import APPLICATION_URL, UvAAdapter

CATALOGUE_URL = "https://www.uva.nl/en/masters/masters-programmes"
EXPIRED_API_URL = "https://www.uva.nl/_restapi/list-json"
GUIDE = "Every programme at the University of Amsterdam has its own entry requirements."


def card(name, path):
    return f"""
      <article class="web-listitem programme-card">
        <a class="web-listitem__link" href="{path}"></a>
        <h2 class="web-listitem__title">{name}</h2>
      </article>
    """


def get_catalogue(adapter, html):
    pages = {CATALOGUE_URL: html, APPLICATION_URL: GUIDE}
    return adapter.parse_catalog_from_fetcher(pages.__getitem__)


CATALOGUE_CARDS = (
    card(
        "Computer Science (joint degree)",
        "/en/masters/masters-programmes/computer-science",
    ),
    card(
        "Geschiedenis (lerarenopleiding)",
        "/lerarenopleidingen/alle-lerarenopleidingen/geschiedenis",
    ),
    card("History", "/en/masters/masters-programmes/history?origin=x"),
    card(
        "Cultural and Social Anthropology",
        "/en/masters/masters-programmes/cultural-and-social-anthropology",
    ),
    card(
        "Cultural and Social Anthropology",
        "/en/masters/masters-programmes/cultural-and-social-anthropology-overview",
    ),
    card(
        "Research Master Business Data Science (joint degree)",
        "https://abs.uva.nl/programmes/business-data-science",
    ),
    card(
        "Advanced Professional Programme",
        "/en/masters/masters-programmes/advanced-professional-programme",
    ),
    card(
        "Third Party",
        "https://uva.nl.example.com/en/masters/masters-programmes/third-party",
    ),
)
CATALOGUE = "".join(CATALOGUE_CARDS)


@pytest.fixture
def adapter(tmp_path):
    path = tmp_path / "programs.json"
    path.write_text(
        json.dumps(
            {
                "programs": [
                    {
                        "id": "uva-lerarenopleiding-geschiedenis-master",
                        "universityId": "the-university-of-amsterdam",
                        "sourceUrl": "https://www.uva.nl/lerarenopleidingen/geschiedenis/geschiedenis.html",
                        "faculty": "Humanities",
                        "degreeType": "MA",
                    },
                    {
                        "id": "uva-cultural-and-social-anthropology-master",
                        "universityId": "the-university-of-amsterdam",
                        "sourceUrl": "https://www.uva.nl/en/programmes/masters/cultural-and-social-anthropology-overview/cultural-and-social-anthropology.html",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    return UvAAdapter(minimum_expected_programmes=5, programmes_path=path)


@pytest.mark.parametrize("reverse_cards", [False, True])
def test_uva_discovers_replacement_catalogue_and_preserves_existing_ids(
    adapter, reverse_cards
):
    html = "".join(reversed(CATALOGUE_CARDS)) if reverse_cards else CATALOGUE

    def fetcher(url):
        if url.startswith(EXPIRED_API_URL):
            raise FetchFailure("HTTP 404", kind="http", status_code=404)
        return {CATALOGUE_URL: html, APPLICATION_URL: GUIDE}[url]

    catalog = adapter.parse_catalog_from_fetcher(fetcher)
    programmes = {item.id: item for item in catalog.programmes}
    assert set(programmes) == {
        "uva-vu-computer-science-msc",
        "uva-lerarenopleiding-geschiedenis-master",
        "uva-history-master",
        "uva-cultural-and-social-anthropology-master",
        "uva-research-master-business-data-science-joint-degree-master",
    }
    assert programmes["uva-lerarenopleiding-geschiedenis-master"].degree_type == "MA"
    assert (
        programmes["uva-lerarenopleiding-geschiedenis-master"].faculty == "Humanities"
    )
    assert programmes["uva-history-master"].source_url == f"{CATALOGUE_URL}/history"
    assert programmes["uva-cultural-and-social-anthropology-master"].source_url == (
        f"{CATALOGUE_URL}/cultural-and-social-anthropology-overview"
    )
    assert catalog.application_opens_at is None
    assert all(item.application_url == APPLICATION_URL for item in catalog.programmes)
    assert all(not item.windows for item in catalog.programmes)
    assert all(item.parse_status == "no-deadline" for item in catalog.programmes)


def test_uva_uses_current_catalogue_when_legacy_api_is_gone():
    def fetcher(url):
        if url.startswith(EXPIRED_API_URL):
            raise FetchFailure("HTTP 404", kind="http", status_code=404)
        return {
            CATALOGUE_URL: card("History", "/en/masters/masters-programmes/history"),
            APPLICATION_URL: GUIDE,
        }[url]

    catalog = UvAAdapter(minimum_expected_programmes=1).parse_catalog_from_fetcher(
        fetcher
    )
    assert [item.id for item in catalog.programmes] == ["uva-history-master"]


@pytest.mark.parametrize(
    "second_card",
    [
        card("History Education", "https://iis.uva.nl/programmes/geschiedenis"),
        card(
            "Lerarenopleiding Geschiedenis", "/lerarenopleidingen/programma/overzicht"
        ),
    ],
)
def test_uva_keeps_distinct_current_programmes_with_overlapping_legacy_id(
    adapter, second_card
):
    adapter.minimum_expected_programmes = 1
    catalog = get_catalogue(
        adapter,
        card(
            "Geschiedenis (lerarenopleiding)",
            "/lerarenopleidingen/alle-lerarenopleidingen/geschiedenis",
        )
        + second_card,
    )
    assert len(catalog.programmes) == 2
    assert "uva-geschiedenis-lerarenopleiding-master" in {
        item.id for item in catalog.programmes
    }


def test_uva_rejects_truncated_catalogue(adapter):
    def fetcher(url):
        assert url == CATALOGUE_URL
        return card("History", "/en/masters/masters-programmes/history")

    with pytest.raises(ValueError, match="expected at least 5"):
        adapter.parse_catalog_from_fetcher(fetcher)


def test_uva_missing_guide_preserves_catalogue_with_warning(adapter):
    def fetcher(url):
        if url == APPLICATION_URL:
            raise FetchFailure("HTTP 404", kind="http", status_code=404)
        assert url == CATALOGUE_URL
        return CATALOGUE

    catalog = adapter.parse_catalog_from_fetcher(fetcher)
    assert len(catalog.programmes) == 5
    assert catalog.warnings[0]["reason"] == "APPLICATION_GUIDE_UNAVAILABLE"
    assert all(p.application_url == p.source_url for p in catalog.programmes)
    assert all(not p.windows for p in catalog.programmes)


def test_uva_catalogue_failure_is_not_suppressed(adapter):
    def fetcher(url):
        raise FetchFailure("HTTP 503", kind="http", status_code=503)

    with pytest.raises(FetchFailure):
        adapter.parse_catalog_from_fetcher(fetcher)


@pytest.mark.parametrize("guide,warning", [(GUIDE, False), ("Access denied", True)])
def test_uva_guide_validation_remains_explicit(adapter, guide, warning):
    pages = {CATALOGUE_URL: CATALOGUE, APPLICATION_URL: guide}
    catalog = adapter.parse_catalog_from_fetcher(pages.__getitem__)
    assert bool(catalog.warnings) is warning
    assert all(not p.windows for p in catalog.programmes)
