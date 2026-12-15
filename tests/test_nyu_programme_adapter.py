import pytest

from gradwindow.http_client import FetchFailure
from gradwindow.programme_adapters.nyu import CATALOG_URL, NYUAdapter


def _card(path: str, title: str, keywords: tuple[str, ...] = ()) -> str:
    metadata = "".join(f'<span class="keyword">{word}</span>' for word in keywords)
    return (
        f'<li class="item"><a href="{path}"><div class="item-container">'
        f'<span class="title">{title}</span>{metadata}</div></a></li>'
    )


def test_nyu_recovers_finder_cards_that_lost_keyword_metadata() -> None:
    adapter = NYUAdapter()
    adapter.minimum_expected_programmes = 6
    drama_path = (
        "/graduate/culture-education-human-development/programs/drama-therapy-ma/"
    )
    cards = [
        _card(
            "/graduate/engineering/programs/computer-science-tandon-ms/",
            "Computer Science Tandon (MS)",
        ),
        _card(drama_path, "Drama Therapy (MA)"),
        _card(
            drama_path.replace("-ma/", "-alternate-licensure-ma/"),
            "Drama Therapy (MA)",
        ),
        _card("/graduate/public-service/programs/executive-mpa/", "Executive (MPA)"),
        _card(
            "/graduate/professional-studies/programs/executive-masters-marketing-strategic-communications/",
            "Marketing and Strategic Communications, Executive (MS)",
        ),
        _card(
            "/graduate/professional-studies/programs/human-capital-ms-ms/",
            "Human Capital Management/Human Capital Analytics and Technology (MS/MS)",
        ),
        _card(
            "/undergraduate/engineering/programs/computer-science-management-technology-bs-ms/",
            "Computer Science/Management of Technology (BS/MS)",
        ),
        _card(
            "/graduate/engineering/programs/computer-science-phd/",
            "Computer Science (PhD)",
        ),
        _card(
            "/graduate/engineering/programs/traffic-engineering-advanced-certificate/",
            "Traffic Engineering (Advanced Certificate)",
        ),
        _card(
            "/undergraduate/engineering/programs/computer-science-bs/",
            "Computer Science (BS)",
        ),
        _card(
            "/undergraduate/engineering/programs/sample-ms/",
            "Sample (MS)",
        ),
        _card(
            "/graduate/unknown-school/programs/sample-ms/",
            "Sample (MS)",
        ),
        _card(
            "https://unrelated.example/graduate/engineering/programs/sample-ms/",
            "Sample (MS)",
        ),
        _card(
            "/graduate/engineering/programs/sample-ms/",
            "Sample (MS)",
            ("Advanced Certificate", "Graduate", "Tandon"),
        ),
    ]

    catalog = adapter.parse_catalog("".join(cards * 2))
    programmes = {programme.id: programme for programme in catalog.programmes}
    assert {key: programme.degree_type for key, programme in programmes.items()} == {
        "nyu-sps-human-capital-management-human-capital-analytics-and-technology-ms-ms": "MS/MS",
        "nyu-sps-marketing-and-strategic-communications-executive-ms": "MS",
        "nyu-steinhardt-drama-therapy-ma": "MA",
        "nyu-tandon-computer-science-management-of-technology-bs-ms": "BS/MS",
        "nyu-tandon-computer-science-tandon-ms": "MS",
        "nyu-wagner-executive-mpa": "MPA",
    }
    assert programmes["nyu-steinhardt-drama-therapy-ma"].source_url == (
        CATALOG_URL.removesuffix("/programs/") + drama_path
    )
    assert catalog.application_opens_at is None
    assert all(not programme.windows for programme in programmes.values())


@pytest.mark.parametrize("detail_available", [True, False])
def test_nyu_checks_the_missing_nursing_degree_on_its_school_site(
    detail_available: bool,
) -> None:
    nursing_url = "https://nursing.nyu.edu/academics/masters/masters-tracks/pediatrics-primary-acute"
    adapter = NYUAdapter()
    adapter.minimum_expected_programmes = 1

    def fetcher(url: str) -> str:
        if url == CATALOG_URL:
            return _card(
                "/graduate/nursing/programs/nurse-midwifery-ms/",
                "Nurse-Midwifery (MS)",
            )
        assert url == nursing_url
        if not detail_available:
            raise FetchFailure("HTTP 503", kind="http", status_code=503)
        return """
        <main>
          <h1>Pediatrics Nurse Practitioner Primary Care/Acute Care</h1>
          <p>Students graduate with an MS degree.</p>
        </main>
        """

    programmes = adapter.parse_catalog_from_fetcher(fetcher).programmes
    assert programmes[0].id == "nyu-nursing-nurse-midwifery-ms"
    assert len(programmes) == (2 if detail_available else 1)
    if detail_available:
        assert programmes[1].id == (
            "nyu-nursing-pediatrics-nurse-practitioner-primary-care-acute-care-ms"
        )
        assert programmes[1].source_url == nursing_url
        assert programmes[1].windows == []
