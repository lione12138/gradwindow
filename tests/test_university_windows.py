from datetime import date

from bs4 import BeautifulSoup

from gradwindow import site


def render(*rows, **kwargs):
    source = site.render_window_list(
        list(rows),
        "Application dates",
        {"course": "Maths & Statistics"},
        {"group": "Arts <Humanities>"},
        {"all": "All applicants"},
        set(),
        today=date(2030, 1, 1),
        **kwargs,
    )
    return BeautifulSoup(source, "html.parser")


def window(key, **changes):
    return {
        "id": key,
        "scopeType": "programme",
        "scopeId": "course",
        "opensAt": "2029-12-01",
        "closesAt": "2030-01-01",
        "applicantCategories": ["all"],
        "intake": "Autumn 2030",
        "round": key,
        "applicationUrl": "https://example.edu/apply",
        "sourceUrl": "https://example.edu/rounds",
        **changes,
    }


def test_window_status_applies_per_round_within_shared_evidence():
    page = render(
        window("exclusive", deadlineSemantics="before"),
        window("last-day"),
        window("later", opensAt="2030-01-02", closesAt="2030-02-03"),
        window("distant", opensAt="2030-07-01", closesAt="2030-08-01"),
    )
    groups = page.select('section[data-windows="official"] .window-rounds')
    assert len(groups) == 1
    assert [row["data-status"] for row in groups[0].select("li")] == [
        "open",
        "future",
        "future",
        "closed",
    ]
    assert page.select_one("#window-last-day span").get_text() == "Open now"
    assert "Before 2030-01-01" in page.select_one("#window-exclusive").get_text()
    assert page.select_one("strong").get_text() == "Maths & Statistics"
    assert [a["href"] for a in page.select(".track-round")] == [
        "../../#round-last-day",
        "../../#round-later",
        "../../#round-distant",
    ]
    assert render(window("x" * 258)).select(".track-round")
    assert not render(window("x" * 321)).select(".track-round")
    assert not page.select("[hidden]")


def test_source_and_scope_survive_window_label_and_sorting():
    page = render(
        window("earlier", scopeType="institution", closesAt="2029-12-10"),
        window("now", scopeType="programme-group", scopeId="group"),
        recurring=True,
    )
    assert [title.get_text() for title in page.select("strong")] == [
        "Arts <Humanities>",
        "Institution-level window",
    ]
    assert "Recurring policy" in page.select_one("#window-now").get_text()
    assert page.select_one("#window-earlier")["data-status"] == "closed"
    assert page.select_one('[data-windows="recurring"]')
    predicted = render(window("estimate"), predicted=True)
    assert "Unofficial estimate" in predicted.select_one("#window-estimate").get_text()
    assert "Open now" not in predicted.select_one("#window-estimate").get_text()
    assert predicted.select_one('[data-windows="predicted"]')
    assert not predicted.select(".track-round")
    assert not page.select(".track-round")
    assert "Source used for estimate" in predicted.get_text()


def test_finder_waits_for_script_and_uses_versioned_asset():
    sources = {"official", "predicted", "deadline-only"}
    day = date(2030, 1, 1)
    page = BeautifulSoup(
        site.university_window_finder("abc123", sources, day), "html.parser"
    )
    assert page.select_one(".window-finder[hidden] input[type=search]")
    assert page.script["src"] == "../../university-windows.js?v=abc123"
    assert [opt["value"] for opt in page.select("#filter-window-status option")] == [
        "",
        "open",
        "future",
        "closed",
        "unknown",
    ]
    assert {opt["value"] for opt in page.select("#filter-window-source option")} == {
        "",
        *sources,
    }
    assert "Open now" not in page.text
    assert "Includes Jan 1" in page.text
    assert "unknown" not in site.university_window_finder(None, {"official"}, day)
    partial_only = site.university_window_finder(None, {"deadline-only"}, day)
    assert len(BeautifulSoup(partial_only, "html.parser").select("select[hidden]")) == 2


def partial(key, **changes):
    return window(
        key,
        universityId="college",
        programmeId="course",
        dataStatus="deadline-only",
        opensAt=None,
        verifiedAt="2029-12-29",
        **changes,
    )


def test_deadlines_stay_separate_with_round_specific_evidence_and_eligibility():
    programme = {"id": "course", "universityId": "college"}
    paused = {**programme, "id": "paused", "admissionStatus": "paused"}
    rows = [
        partial("past", closesAt="2029-12-31"),
        partial("expired", deadlineSemantics="before"),
        {**partial("paused"), "programmeId": "paused"},
        {**partial("wrong-school"), "universityId": "other"},
        {**partial("wrong-type"), "dataStatus": "estimate"},
        partial("exclusive", deadlineSemantics="before", closesAt="2030-01-05"),
        partial(
            "today",
            cutoffTime="12:00+08:00",
            restriction={
                "en": "A & B <required>",
                "sourceUrl": "https://example.edu/r",
            },
            intake="January 2030",
        ),
    ]
    current = site.active_school_deadlines(rows, [programme, paused], date(2030, 1, 1))
    assert list(current) == ["college"]
    page = BeautifulSoup(
        site.render_school_deadlines(
            current["college"], {"course": "A & B"}, {"all": "All applicants"}, {}
        ),
        "html.parser",
    )
    assert len(page.select('[data-windows="deadline-only"] strong')) == 1
    assert not page.select("[hidden], .track-round, .compare-round")
    assert [row["id"] for row in page.select(".window-rounds li")] == [
        "window-today",
        "window-exclusive",
    ]
    today, later = page.select('[data-status="unknown"]')
    assert "Due January 1, 2030 at 12:00 UTC+08:00" in today.text
    assert "January 2030" in today.text and "All applicants" not in today.text
    assert today.select_one('a[href$="/r"]').text == "A & B <required>"
    assert today.select_one('a[href$="/apply"]')
    assert today.select_one('a[href$="/rounds"]')
    assert 'datetime="2029-12-29"' in str(today)
    assert "Before January 5, 2030" in later.text and "All applicants" in later.text
    assert not later.select('a[href$="/r"]')


def test_summary_distinguishes_estimates_policy_and_unknown_openings():
    def summary(verified, recurring, estimates):
        return BeautifulSoup(
            site.render_university_summary(
                verified,
                recurring,
                estimates,
                {},
                date(2030, 1, 1),
                set(),
                {"course": "Course"},
                {},
                {"all": "All applicants"},
                {},
                deadlines=[partial("partial")],
            ),
            "html.parser",
        )

    page = summary([], [], [window("estimated")])
    assert "0 verified · 0 recurring · 1 estimated" in page.select("li")[1].text
    assert "Next deadline" not in page.text
    assert "Only estimates" in page.text
    assert page.select_one('a[href="#window-estimated"]')
    assert page.select_one('a[href="#window-partial"]')
    assert "no confirmed opening date" in page.text
    page = summary(
        [window("later", opensAt="2030-01-02", closesAt="2030-01-03")],
        [window("active"), window("same-date")],
        [window("estimate")],
    )
    assert "0 verified · 2 recurring · 1 estimated" in page.select("li")[1].text
    first = page.select_one(".window-highlight")
    assert "2 rounds share this date" in first.text
    assert first.a["href"] == "#window-active"
    assert page.select_one('a[href="#window-later"]')
    assert "tracked windows" not in summary([], [], []).text


def test_round_comparison_never_leaks_to_a_sibling_or_unofficial_window():
    topic = ("data-science", 3)
    mapping = {"same-day": topic, "exclusive": topic}
    rows = [
        window("exclusive", deadlineSemantics="before"),
        window("same-day"),
        window("another"),
    ]
    page = render(*rows, round_topics=mapping)
    assert len(page.select(".window-rounds")) == 1
    assert len(page.select(".compare-round")) == 1
    link = page.select_one("#window-same-day .compare-round")
    assert link["href"] == "../../subjects/data-science/#round-same-day"
    assert "Data Science at 3 universities" in link.text
    assert "Applicants: All applicants" in page.text
    assert site.applicant_text(window("visa"), {"all": "Applicants with A & B"}) == (
        "Applicants with A &amp; B"
    )
    assert not render(*rows, round_topics=mapping, predicted=True).select(
        ".compare-round"
    )
    assert not render(*rows, round_topics=mapping, recurring=True).select(
        ".compare-round"
    )


def test_large_list_layout_counts_distinct_evidence_groups_not_rounds():
    rows = [window(str(i)) for i in range(50)]
    assert not render(*rows).select("[data-long-list]")
    distinct = [dict(r, intake=r["id"]) for r in rows]
    page = render(*distinct, window("repeat", intake="0"))
    assert len(page.select("[data-long-list] > ul > li")) == 50
    assert "--round-count:2" in page.select_one("#window-repeat").parent.parent["style"]
