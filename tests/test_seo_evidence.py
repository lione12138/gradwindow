import json
from datetime import date

from bs4 import BeautifulSoup

from gradwindow import site


def test_unsupported_cycles_are_not_promised_in_school_titles():
    today = date(2030, 1, 1)
    row = {"opensAt": "2029-12-01", "closesAt": "2030-02-15"}
    assert site.university_cycle_year([row], 2030, today) is None
    assert "None" not in site.university_page_title("Test", None)
    rows = [{**row, "intakeDetails": {"cycleYear": year}} for year in (2032, 2031)]
    assert site.university_cycle_year(rows, 2030, today) == 2031
    assert site.university_cycle_year(rows, 2032, today) == 2032
    assert site.university_cycle_year(rows, 2034, date(2034, 1, 1)) == 2032


def test_school_and_deadline_pages_share_reviewed_dates_and_evidence(
    tmp_path, monkeypatch
):
    today = date(2030, 1, 1)
    school = {
        "id": "example",
        "school": "Example College",
        "schoolZh": "示例学院",
        "qsPosition": 1,
        "rankDisplay": "1",
        "country": "Example",
        "admissionsDiscovery": "verified",
        "homepageUrl": "https://example.edu/",
        "admissionsUrl": "https://example.edu/graduate?a=1&b=2",
    }
    window = {
        "id": "reviewed",
        "universityId": "example",
        "scopeType": "programme",
        "scopeId": "test",
        "intake": "Fall 2031",
        "intakeDetails": {"cycleYear": 2031, "term": "fall"},
        "applicantCategories": ["group"],
        "round": "Round 2",
        "opensAt": "2029-11-01",
        "closesAt": "2030-02-01",
        "applicationUrl": "https://example.edu/apply",
        "sourceUrl": "https://example.edu/dates?a=1&b=2",
        "verifiedAt": "2029-12-15",
    }
    excluded = [
        dict(
            window,
            id=key,
            closesAt="2030-03-01",
            opensAt="2030-03-01",
            sourceUrl="https://example.edu/withdrawn",
        )
        for key in ("missing", "pending", "unavailable")
    ]
    before = dict(
        window, id="expired", closesAt=today.isoformat(), deadlineSemantics="before"
    )
    policy = {
        **window,
        "id": "mapped",
        "dateBasis": "official-recurring-policy",
        "policyCheckedAt": "2029-12-07",
    }
    del policy["verifiedAt"]
    applications = [*excluded, window, before]
    predictions = [
        dict(excluded[0], id="shifted", basedOnRecordId="pending"),
        dict(excluded[0], id="orphan", basedOnRecordId="unknown"),
    ]
    other = dict(school, id="other", school="Other College", qsPosition=2)
    empty = dict(school, id="empty", school="Empty College", country="Empty")
    del empty["admissionsUrl"]
    fixtures = {
        site.UNIVERSITIES_PATH: {"universities": [school, other, empty]},
        site.APPLICATIONS_PATH: {"applications": applications},
        site.PREDICTIONS_PATH: {"predictions": predictions},
        site.RECURRING_WINDOWS_PATH: {"recurringWindows": [policy]},
        site.MONITOR_STATE_PATH: {"universities": {}},
        site.GLOBAL_RANKINGS_PATH: {"rankings": {}},
        site.PROGRAMS_PATH: {"programs": [{"id": "test", "name": "A & B"}]},
        site.PROGRAMME_GROUPS_PATH: {"groups": []},
        site.APPLICANT_CATEGORIES_PATH: {
            "categories": [{"id": "group", "labelEn": "Group A"}]
        },
    }
    monkeypatch.setattr(site, "read_json", lambda path, *_: fixtures[path])
    condition = {
        "text": "Only applicants with A & B <required>.",
        "sourceUrl": "https://example.edu/restrictions",
    }

    def conditions(rows):
        assert [row["id"] for row in rows] == ["reviewed", "expired"]
        return {"reviewed": condition}

    monkeypatch.setattr(site, "official_prerequisites", conditions)
    statuses = {
        "reviewed": "current",
        "expired": "current",
        "pending": "needs-review",
        "unavailable": "source-unavailable",
    }
    blocked = site.seo_excluded_record_ids(
        {"recordTrustStatuses": statuses}, applications
    )
    assert blocked == {"missing", "pending", "unavailable"}
    urls = site.generate_index_pages(
        tmp_path, site.DEFAULT_SITE_URL, today, quarantined_record_ids=blocked
    )
    sources = site.render_sources_page(site.DEFAULT_SITE_URL, blocked)
    assert "2030-03" not in sources
    assert "2030-03" not in site.render_sitemap(urls)

    def load(part):
        return BeautifulSoup(
            (tmp_path / part / "index.html").read_text(encoding="utf8"), "html.parser"
        )

    page = load("university/example")
    timeline = load("deadline/2030-02")
    assert "under review" in page.get_text()
    assert page.select_one("details ul").get_text() == "A & B"
    assert not page.select("details time, details a")
    assert page.select_one('span[lang="zh-CN"]').get_text() == school["schoolZh"]
    about = json.loads(page.find("script", type="application/ld+json").string)[0][
        "about"
    ]
    assert about == {
        "@type": "CollegeOrUniversity",
        "name": school["school"],
        "alternateName": school["schoolZh"],
        "url": school["homepageUrl"],
    }
    assert "Before 2030-01-01" in page.select_one("#window-expired").get_text()
    assert page.select_one(".window-highlight a")["href"] == "#window-reviewed"
    assert "February 1, 2030" in page.select_one(".window-highlight").get_text()
    assert page.select_one("#window-reviewed")
    assert timeline.select_one('a[href="../../university/example/#window-reviewed"]')
    assert "year mapped" in timeline.get_text()
    country = load("country/example")
    for soup in (page, timeline, country):
        assert "withdrawn" not in str(soup)
        assert "Round 2" in soup.get_text()
        assert "Group A" in soup.get_text()
        assert "Fall 2031" in soup.get_text()
        assert condition["text"] in soup.get_text()
        assert soup.select_one('a[href="https://example.edu/restrictions"]')
        assert soup.select_one('a[href="https://example.edu/dates?a=1&b=2"]')
        assert soup.find("required") is None
        schema = json.loads(soup.find("script", type="application/ld+json").string)[0]
        assert schema["dateModified"] == "2029-12-15"
        assert schema["name"] == soup.h1.get_text()
    assert country.select_one('a[href="../../university/example/#window-reviewed"]')
    assert "1 of 2" in country.select_one('meta[name="description"]')["content"]
    first, second = country.select(".country-schools li")
    assert first.select_one('a[href="https://example.edu/"]')
    assert first.select_one('a[href="https://example.edu/graduate?a=1&b=2"]')
    assert "No upcoming" in second.get_text()
    assert not second.select("time")
    empty_country = load("country/empty")
    assert (
        "No upcoming" in empty_country.select_one('meta[name="description"]')["content"]
    )
    assert "Applications may still be open" in empty_country.get_text()
    assert empty_country.select_one('a[href="https://example.edu/"]')
    assert "Admissions entry" not in empty_country.get_text()
    ics = (tmp_path / "university/example/deadlines.ics").read_text(encoding="utf8")
    assert ics.count("BEGIN:VEVENT") == 2
    assert "UID:expired-" not in ics
    assert "withdrawn" not in ics
    assert "Official recurring day/month policy" in ics
    assert "DTSTAMP:20291207T000000Z" in ics
    assert condition["sourceUrl"] in ics


def test_round_groups_require_matching_evidence_and_eligibility():
    first = {
        "id": "one",
        "scopeType": "programme",
        "scopeId": "example",
        "opensAt": "2030-02-01",
        "closesAt": "2030-03-01",
        "round": "First",
        "intake": "Autumn",
        "applicantCategories": ["international"],
        "applicationUrl": "https://example.edu/apply",
        "sourceUrl": "https://example.edu/dates",
    }
    second = dict(first, id="two", round="Second", closesAt="2030-05-01")
    other = dict(second, id="three", applicantCategories=["local"])
    extra = dict(second, id="four", sourceUrl="https://example.edu/other")
    restricted = dict(second, id="five", round="Restricted")
    result = site.render_window_list(
        [first, second, other, extra, restricted],
        "Windows",
        {},
        {},
        {},
        set(),
        prerequisites={
            "five": {"text": "Invitation required", "sourceUrl": first["sourceUrl"]}
        },
    )
    soup = BeautifulSoup(result, "html.parser")
    assert len(soup.select(".window-rounds")) == 4
    assert len(soup.select(".window-rounds > li")) == 5
    assert (
        soup.select_one("#window-one").parent is soup.select_one("#window-two").parent
    )
    assert "2030-05-01" in soup.select_one("#window-two").get_text()
    assert (
        "Invitation required"
        in soup.select_one("#window-five").parent.parent.get_text()
    )
    assert (
        "Invitation required"
        not in soup.select_one("#window-two").parent.parent.get_text()
    )
