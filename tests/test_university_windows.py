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
    page = BeautifulSoup(site.university_window_finder("abc123"), "html.parser")
    assert page.select_one(".window-finder[hidden] input[type=search]")
    assert page.script["src"] == "../../university-windows.js?v=abc123"
    assert [option["value"] for option in page.select("option")] == [
        "",
        "open",
        "future",
        "closed",
    ]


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
