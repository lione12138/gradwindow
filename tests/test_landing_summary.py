from datetime import date

from bs4 import BeautifulSoup

from gradwindow.site import (
    landing_focus,
    landing_metadata,
    landing_navigation,
    render_landing_summary,
)


def _window(month, source, **fields):
    return {
        "id": source,
        "scopeType": "programme",
        "scopeId": "course",
        "applicationUrl": "https://example.invalid/apply",
        "applicantCategories": ["overseas"],
        "round": "Round A",
        "universityId": "example",
        "intake": "A & B",
        "opensAt": f"2027-{month}-01",
        "closesAt": f"2027-{month}-20",
        "sourceUrl": f"https://example.invalid/{source}",
        **fields,
    }


def _page(rows, mode="intake", today=date(2027, 1, 1)):
    return BeautifulSoup(
        render_landing_summary(
            rows,
            {
                "example": {"school": "A & B", "country": "Finland"},
                "second": {"school": "B", "country": "Sweden"},
            },
            mode,
            today,
            {"course": "Data & Society"},
            {},
            {"overseas": "International students"},
            {
                "dates": {
                    "text": "Portfolio",
                    "sourceUrl": "https://example.invalid/req",
                }
            },
        ),
        "html.parser",
    )


def test_landing_ranges_and_evidence_stay_with_their_source_type():
    rows = [
        (_window("03", "basis"), "predicted"),
        (_window("01", "dates"), "official"),
        (_window("02", "policy"), "recurring"),
    ]
    soup = _page(rows, "opening")
    assert "3 application windows across 1 university" in soup.get_text()
    assert len(soup.select("article")) == 1
    assert soup.select_one("h3 a").get_text() == "A & B"
    focus = soup.select_one('[data-season="open"] .season-example')
    assert focus.a["href"] == "../../university/example/#window-dates"
    assert focus.a.get_text() == "Data & Society"
    assert "International students" in focus.get_text()
    assert "Portfolio" in focus.get_text()
    assert focus.select_one('a[href="https://example.invalid/req"]')
    assert focus.select_one('a[href="https://example.invalid/apply"]')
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
    soup = _page(rows, today=date(2027, 5, 1))
    assert "3 application windows across 2 universities" in soup.get_text()
    first, second = soup.select("article p")
    assert "Before April 20, 2027" in first.get_text()
    assert first.get_text().count("April 20, 2027") == 2
    assert "example" in first.a.get_text()
    assert first.a["href"] == "https://example.invalid/early"
    assert second.a.get_text() == "Official source"
    assert "Before" not in second.get_text()


def test_focus_preserves_exclusive_cutoff_and_ignores_forecasts():
    rows = [
        (_window("04", "exclusive", deadlineSemantics="before"), "official"),
        (_window("04", "inclusive"), "recurring"),
        (_window("04", "guess", closesAt="2027-04-17"), "predicted"),
        (_window("05", "later"), "official"),
    ]
    assert landing_focus(rows, date(2027, 4, 15)) == ("open", rows[0])
    last_day = _page(rows, today=date(2027, 4, 20))
    focus = last_day.select_one(".season-example")
    assert "Recurring policy" in focus.get_text()
    assert focus.a["href"].endswith("#window-inclusive")
    assert landing_focus(rows, date(2027, 4, 21)) == ("later", rows[3])
    assert landing_focus(rows, date(2027, 6, 1)) == ("past", None)


def test_future_uses_earliest_opening_and_keeps_schools_separate():
    rows = [
        (_window("04", "first", closesAt="2027-09-01"), "official"),
        (_window("05", "second"), "official"),
        (_window("01", "estimate", universityId="second"), "predicted"),
    ]
    page = _page(rows)
    assert page.select_one('[data-season="later"] .season-example a')["href"].endswith(
        "#window-first"
    )
    assert not page.select('[data-season="estimates"] .season-example')
    assert "Source used for estimate" in page.select_one("[data-season=estimates]").text


def test_archive_and_unofficial_metadata_and_navigation_never_promise_open_dates():
    states = {"2026-fall": "past", "2027-spring": "open", "2027-fall": "later"}
    nav = landing_navigation("2026-fall", "intake", states)
    assert "../2027-fall/" in nav and "spring" not in nav
    assert not landing_navigation("2027-fall", "intake", states)
    for state, phrase in (("past", "Archive"), ("estimates", "Estimates only")):
        title, desc = landing_metadata("January 2027", "opening", state)
        assert phrase in title and 120 <= len(desc) <= 180
    assert "estimates" in landing_navigation(
        "2027-01", "opening", {"2027-01": "estimates"}
    )
