from datetime import date

from bs4 import BeautifulSoup

from gradwindow import site


def test_country_timeline_counts_each_verified_round_once(tmp_path, monkeypatch):
    school = {
        "id": "college",
        "school": "A & B University",
        "country": "United Kingdom",
        "qsPosition": 1,
        "rankDisplay": "1",
        "homepageUrl": "https://example.edu/",
    }
    policy_school = dict(school, id="mapped", country="Netherlands")
    unranked = dict(school, id="other", qsPosition=None)

    def window(key, opens, closes, **updates):
        return {
            "id": key,
            "universityId": "college",
            "scopeType": "programme",
            "scopeId": "course",
            "intake": "Fall 2030",
            "round": key,
            "applicantCategories": ["group"],
            "opensAt": opens,
            "closesAt": closes,
            "verifiedAt": "2029-12-31",
            "applicationUrl": "https://example.edu/apply",
            "sourceUrl": f"https://example.edu/{key}?a=1&b=2",
            **updates,
        }

    before = {"deadlineSemantics": "before"}
    applications = [
        window("march", "2030-03-04", "2030-07-01"),
        window("inclusive", "2030-01-10", "2030-02-12"),
        window("exclusive", "2030-01-01", "2030-02-12", **before),
        window("next", "2030-02-01", "2030-06-01"),
        window("also", "2030-02-02", "2030-05-01"),
        window("today", "2029-12-01", "2030-01-10"),
        window("expired", "2029-12-01", "2030-01-10", **before),
        window("pending", "2030-04-02", "2030-05-04"),
        window("other", "2030-04-01", "2030-05-01", universityId="other"),
    ]
    forecast = window("estimate", "2030-08-01", "2030-10-01", basedOnRecordId="today")
    policy = window(
        "policy",
        "2030-04-04",
        "2030-11-01",
        dateBasis="official-recurring-policy",
        policyCheckedAt="2029-12-31",
    )
    del policy["verifiedAt"]
    deadlines = [
        {
            **window("partial", None, "2030-12-01"),
            "dataStatus": "deadline-only",
            "programmeId": "course",
        }
    ]
    fixtures = {
        site.UNIVERSITIES_PATH: {"universities": [school, policy_school, unranked]},
        site.APPLICATIONS_PATH: {"applications": applications},
        site.PREDICTIONS_PATH: {"predictions": [forecast]},
        site.RECURRING_WINDOWS_PATH: {
            "recurringWindows": [policy, dict(policy, universityId="mapped", id="rule")]
        },
        site.MONITOR_STATE_PATH: {"universities": {}},
        site.GLOBAL_RANKINGS_PATH: {"rankings": {}},
        site.PROGRAMS_PATH: {
            "programs": [{"id": "course", "name": "A <B>", "universityId": "college"}]
        },
        site.PROGRAMME_GROUPS_PATH: {"groups": []},
        site.APPLICANT_CATEGORIES_PATH: {
            "categories": [{"id": "group", "labelEn": "Group <A>"}]
        },
    }
    monkeypatch.setattr(site, "read_json", lambda path, *_: fixtures[path])
    requirement = {"text": "Submit A & B", "sourceUrl": "https://example.edu/docs"}
    monkeypatch.setattr(site, "official_prerequisites", lambda _: {"next": requirement})
    site.generate_index_pages(
        tmp_path,
        site.DEFAULT_SITE_URL,
        date(2030, 1, 10),
        quarantined_record_ids={"pending"},
        reviewed_deadlines=deadlines,
    )

    def country(slug):
        path = tmp_path / "country" / slug / "index.html"
        return BeautifulSoup(path.read_text(encoding="utf8"), "html.parser")

    page = country("united-kingdom")
    assert "in the United Kingdom" in page.h1.text
    assert len(page.select(".country-schools li")) == 1
    assert page.select_one('.country-schools a[href$="#window-today"]')
    timeline = page.select_one(".country-timeline")
    jan, feb, mar = timeline.select("details")
    assert jan.has_attr("open") and not feb.has_attr("open")
    assert jan.summary.text == "January 2030 · 1 deadline"
    assert feb.summary.text == "February 2030 · 2 openings · 2 deadlines"
    assert mar.summary.text == "March 2030 · 1 opening"
    assert [p["data-event"] for p in feb.select("[data-event]")] == [
        "opening",
        "deadline",
    ]
    assert "Before February 12, 2030" in feb.text
    assert "Before January 10" not in jan.text
    assert "A & B University · A <B>" in feb.text
    assert "Group <A>" in feb.text and "Fall 2030" in feb.text
    assert "Submit A & B" in feb.text
    assert feb.select_one('a[href="https://example.edu/docs"]')
    assert feb.select_one('a[href="https://example.edu/next?a=1&b=2"]')
    assert [link["href"] for link in timeline.select('a[href*="#window-"]')] == [
        f"../../university/college/#window-{key}"
        for key in ("today", "next", "exclusive", "march")
    ]
    mapped = country("netherlands")
    assert not mapped.select(".country-timeline")
    assert "in the Netherlands" in mapped.h1.text
    assert "Recurring policy" in mapped.select_one(".country-schools").text


def test_month_breakdown_links_each_schools_first_event_by_kind():
    def row(uid, key, opens="2029-12-10", **updates):
        return {
            "id": key,
            "universityId": uid,
            "scopeType": "programme",
            "scopeId": "p",
            "intake": "Fall 2030",
            "round": key,
            "applicantCategories": ["group"],
            "opensAt": opens,
            "closesAt": "2030-01-20",
            "verifiedAt": "2029-12-31",
            "sourceUrl": f"https://example.edu/{key}",
            **updates,
        }

    rows = [
        row("a", "same-day"),
        row("b", "b-only"),
        row("a", "exclusive", deadlineSemantics="before"),
        row("a", "last", "2030-01-18"),
        row("a", "first", "2030-01-12"),
    ]
    result = site.render_country_timeline(
        rows, date(2030, 1, 1), {"a": "Z <College>", "b": "B"}, {"p": "P"}, {}, {}, {}
    )
    page = BeautifulSoup(result, "html.parser")
    breakdown = page.select_one(".timeline-schools")
    assert "2 universities" in breakdown.summary.text
    first, last = breakdown.select("li")
    assert first.b.text == "B" and last.b.text == "Z <College>"
    assert first.a["href"] == "../../university/b/#window-b-only"
    assert {a.text: a["href"] for a in last.select("a")} == {
        "2 openings": "../../university/a/#window-first",
        "2 deadlines": "../../university/a/#window-exclusive",
    }
