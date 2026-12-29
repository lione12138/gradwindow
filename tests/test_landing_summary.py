from bs4 import BeautifulSoup

from gradwindow.site import render_landing_summary


def _window(month, source, **fields):
    return {
        "universityId": "example",
        "intake": "A & B",
        "opensAt": f"2027-{month}-01",
        "closesAt": f"2027-{month}-20",
        "sourceUrl": f"https://example.invalid/{source}",
        **fields,
    }


def test_landing_ranges_and_evidence_stay_with_their_source_type():
    rows = [
        (_window("03", "basis"), "predicted"),
        (_window("01", "dates"), "official"),
        (_window("02", "policy"), "recurring"),
    ]
    soup = BeautifulSoup(
        render_landing_summary(rows, {"example": "A & B"}, "opening"),
        "html.parser",
    )
    assert "3 application windows across 1 university" in soup.get_text()
    assert len(soup.select("article")) == 1
    assert soup.select_one("h2 a").get_text() == "A & B"
    sections = soup.select("article p")
    assert len(sections) == 3
    for section, month, label, source in zip(
        sections,
        ("January", "February", "March"),
        ("verified", "recurring-policy", "unofficial calendar-shift reference"),
        ("dates", "policy", "basis"),
        strict=True,
    ):
        assert label in section.strong.get_text()
        assert f"{month} 1, 2027" in section.get_text()
        assert f"{month} 20, 2027" in section.get_text()
        assert section.get_text().count("2027") == 2
        assert section.a["href"] == f"https://example.invalid/{source}"
        assert "example" not in section.a.get_text()
    assert sections[-1].a.get_text() == "Source used for estimate"


def test_shared_day_keeps_exclusive_cutoff_and_identifies_example_source():
    rows = [
        (_window("04", "inclusive"), "official"),
        (_window("04", "early", deadlineSemantics="before"), "official"),
        (_window("04", "another", universityId="second"), "official"),
    ]
    soup = BeautifulSoup(
        render_landing_summary(rows, {"example": "A", "second": "B"}, "intake"),
        "html.parser",
    )
    assert "3 application windows across 2 universities" in soup.get_text()
    first, second = soup.select("article p")
    assert "Before April 20, 2027" in first.get_text()
    assert first.get_text().count("April 20, 2027") == 2
    assert "example" in first.a.get_text()
    assert first.a["href"] == "https://example.invalid/early"
    assert second.a.get_text() == "Official source"
    assert "Before" not in second.get_text()
