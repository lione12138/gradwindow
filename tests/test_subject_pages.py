import json
from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from gradwindow import site

DAY = date(2030, 1, 1)
BASE = "https://example.org"
PROGRAMMES = {"p": "MSc Data Science", "joint": "Data Science and Law"}


def window(key, **fields):
    return {
        "id": key,
        "scopeType": "programme",
        "scopeId": "p",
        "universityId": key,
        "intake": "Fall 2030",
        "opensAt": "2029-09-01",
        "closesAt": "2030-02-12",
        "applicantCategories": ["abroad"],
        "round": "Main",
        "sourceUrl": "https://example.edu/source?a=1&b=2",
        "verifiedAt": "2029-12-01",
        **fields,
    }


def test_subject_comparison_requires_distinct_schools_and_live_programme_rounds():
    rows = [
        window("a"),
        window("b"),
        window("repeat", universityId="b"),
        window("early", closesAt="2030-01-01", deadlineSemantics="before"),
        window("group", scopeType="programme-group"),
        window("unrelated", scopeId="joint"),
    ]
    assert site.subject_windows(rows, PROGRAMMES, DAY) == {}
    rows.append(window("c", closesAt="2030-01-01"))
    topics = site.subject_windows(rows, PROGRAMMES, DAY)
    assert [r["id"] for r in topics["data-science"]] == ["c", "a", "b", "repeat"]


def test_same_title_only_links_to_its_own_entry_guide(tmp_path):
    school = "mcmaster-university"
    rows = [
        window("masc", universityId=school, scopeId="mcmaster-civil-engineering-masc"),
        window("meng", universityId=school, scopeId="mcmaster-civil-engineering-meng"),
        window("other", universityId=school, scopeId="different-degree"),
        window("a", scopeId="mcmaster-civil-engineering-masc"),
        window("b"),
    ]
    programmes = {row["scopeId"]: "Civil Engineering" for row in rows}
    site.generate_subject_pages(
        tmp_path,
        BASE,
        site.subject_windows(rows, programmes, DAY),
        {school: "McMaster", "a": "A", "b": "B"},
        programmes,
        {"abroad": "International"},
        {},
        DAY,
        None,
    )
    doc = tmp_path / "subjects/civil-engineering/index.html"
    page = BeautifulSoup(doc.read_text(encoding="utf8"), "html.parser")
    for degree in ("masc", "meng"):
        link = page.select_one(f'#round-{degree} a[href*="/guides/"]')
        assert link["href"].endswith(f"/#mcmaster-{degree}")
    for key in ("other", "a", "b"):
        assert not page.select(f'#round-{key} a[href*="/guides/"]')


def test_subject_pages_link_rounds_and_keep_evidence(tmp_path):
    rows = [
        window("a", opensAt="2030-01-20", closesAt="2030-01-24"),
        window("b", opensAt="2030-01-10", closesAt="2030-02-02"),
        window("c", deadlineSemantics="before"),
    ]
    topics = site.subject_windows(rows, PROGRAMMES, DAY)
    urls = dict(
        site.generate_subject_pages(
            tmp_path,
            BASE,
            topics,
            {k: k + " & College" for k in "abc"},
            PROGRAMMES,
            {"abroad": "International"},
            {"c": {"text": "Form & fee", "sourceUrl": "https://example.edu/fee"}},
            DAY,
            "abc123",
        )
    )
    assert len(urls) == 3
    assert urls[BASE + "/subjects/data-science/"] == "2029-12-01"
    for url in urls:
        doc = tmp_path / url.removeprefix(BASE + "/") / "index.html"
        page = BeautifulSoup(doc.read_text(encoding="utf8"), "html.parser")
        assert page.select_one('link[rel="canonical"]')["href"] == url
        assert (
            urljoin(url, page.select_one('link[rel="stylesheet"]')["href"])
            == BASE + "/styles.css?v=abc123"
        )
        schema = json.loads(
            page.select_one('script[type="application/ld+json"]').string
        )[0]
        assert schema["name"] == page.h1.get_text()
        if "/guides/" in url:
            assert schema["@type"] == "WebPage"
            assert "Form & fee" in page.get_text()
        elif url.endswith("/subjects/"):
            assert page.select_one('a[href="./data-science/"]')
            assert page.select_one('nav.subject-areas a[href="#area-computing"]')
            assert page.select_one('#area-computing h3 a[href="./data-science/"]')
            assert not page.select_one("#area-health")
            assert page.select_one("form.subject-search[hidden]")
            assert page.select_one('script[src="../subject-directory.js?v=abc123"]')
            jump = page.select_one('a[href="./data-science/#round-c"]')
            assert "Before February 12, 2030" in jump.get_text()
            assert "3 programmes" in jump.find_parent("article").get_text()
            assert "Applicants: International" in jump.parent.get_text()
            assert "c & College" in jump.parent.get_text()
        else:
            assert [
                a["href"].split("#window-")[1]
                for a in page.select('a[href*="#window-"]')
            ] == ["c", "b", "a"]
            item = page.select_one(".month-deadlines li")
            deadline = page.select_one('[data-next="deadline"]')
            assert deadline.a["href"] == "#round-c"
            assert deadline.a.get_text() == PROGRAMMES["p"]
            assert deadline.time["datetime"] == "2030-02-12"
            assert deadline.time.get_text() == "Before February 12, 2030"
            assert "c & College · Fall 2030" in deadline.get_text()
            assert "Round: Main · Applicants: International" in deadline.get_text()
            assert "Requirement: Form & fee" in deadline.small.get_text()
            assert item["data-requirement"] == "Form & fee"
            opening = page.select_one('[data-next="opening"]')
            assert opening.a["href"] == "#round-b"
            assert opening.time["datetime"] == "2030-01-10"
            assert opening.time.get_text() == "January 10, 2030"
            assert item["data-programme"] == "p"
            assert item["id"] == "round-c"
            tracking = item.select_one("a.track-round")
            assert tracking["href"] == "../../#round-c"
            assert tracking["target"] == "_blank"
            assert "noopener" in tracking["rel"]
            assert item["data-university"] == "c"
            assert item["data-intake"] == "Fall 2030"
            assert item["data-applicants"] == "abroad"
            assert "Opened September 1, 2029" in item.get_text()
            assert "Opens January 10, 2030" in page.select_one("#round-b").text
            assert item.select_one("b time")["datetime"] == "2030-02-12"
            assert item.select_one("b time").get_text() == "Before February 12, 2030"
            assert page.select_one("form.subject-filters[hidden]")
            assert page.select_one(
                'script[defer][src="../../subject-filters.js?v=abc123"]'
            )
            assert "Before February 12, 2030" in item.get_text()
            assert "Applicants: International" in item.get_text()
            assert "c & College" in item.get_text()
            assert item.select_one('a[href="https://example.edu/fee"]')
            assert item.select_one('a[href="https://example.edu/source?a=1&b=2"]')


def test_subject_filters_preserve_sessions_categories_and_verified_links(tmp_path):
    sessions = ["February & July", "Fall 2030", 'Term "2"']
    rows = [
        window(
            key,
            intake=label,
            intakeDetails={"cycleYear": year},
            applicantCategories=groups,
            opensAt="2030-02-01",
            applicationUrl="https://example.edu/apply?a=1&b=2",
        )
        for key, label, year, groups in zip(
            "abc",
            sessions,
            (2030, 2030, 2031),
            (["all"], ["domestic"], ["domestic", "abroad"]),
            strict=True,
        )
    ]
    rows[0]["applicationUrl"] = rows[0]["sourceUrl"]
    site.generate_subject_pages(
        tmp_path,
        BASE,
        site.subject_windows(rows, PROGRAMMES, DAY),
        {"a": "A & B", "b": "B", "c": "C"},
        PROGRAMMES,
        {
            "all": "All applicants",
            "domestic": "Applicants with a local degree",
            "abroad": "Other & abroad",
        },
        {},
        DAY,
        None,
    )
    folder = tmp_path / "subjects"
    hub = BeautifulSoup(
        (folder / "index.html").read_text(encoding="utf8"), "html.parser"
    )
    assert "Next opening" in hub.select_one('a[href$="#round-a"]').get_text()
    page = BeautifulSoup(
        (folder / "data-science/index.html").read_text(encoding="utf8"), "html.parser"
    )
    assert "2030 and 2031 Entry" in page.h1.get_text()
    assert not page.select_one('[data-next="deadline"]')
    assert page.select_one('[data-next="opening"] a')["href"] == "#round-a"
    assert (
        "2030 and 2031 entry" in page.select_one('meta[name="description"]')["content"]
    )
    assert (
        page.select_one("select[name=university] option[value=a]").get_text() == "A & B"
    )
    assert [o["value"] for o in page.select("select[name=compare] option")] == [
        "",
        "a",
        "b",
        "c",
    ]
    assert {o["value"] for o in page.select("select[name=intake] option")} == {
        "",
        *sessions,
    }
    assert {o["value"] for o in page.select("select[name=applicant] option")} == {
        "",
        "domestic",
        "abroad",
        "all",
    }
    assert page.select_one("#round-c")["data-applicants"] == "domestic abroad"
    assert page.select_one("#round-c")["data-intake"] == sessions[2]
    assert "Applicants with a local degree" in page.select_one("#round-b").get_text()
    assert "Applicants: Applicants" not in page.get_text()
    assert page.select_one('#round-b a[href="https://example.edu/apply?a=1&b=2"]')
    assert (
        len(page.select('#round-a a[href="https://example.edu/source?a=1&b=2"]')) == 1
    )
    assert site.subject_entry_years([*rows, window("unknown")]) == ""


def test_subject_counts_separate_programmes_from_rounds_and_eligibility(tmp_path):
    rows = [
        window("a"),
        window("second", universityId="a", round="Round 2", closesAt="2030-04-02"),
        window("other", universityId="a", applicantCategories=["domestic"]),
        window("b"),
        window("c", deadlineSemantics="before"),
    ]
    site.generate_subject_pages(
        tmp_path,
        BASE,
        site.subject_windows(rows, PROGRAMMES, DAY),
        {k: k.upper() for k in "abc"},
        PROGRAMMES,
        {"abroad": "International", "domestic": "Domestic"},
        {},
        DAY,
        None,
    )
    page = BeautifulSoup(
        (tmp_path / "subjects/data-science/index.html").read_text(encoding="utf8"),
        "html.parser",
    )
    assert page.select_one(".subject-counts span").get_text() == (
        "3 programmes · 3 universities · 5 verified windows"
    )
    assert page.select_one('[data-next="deadline"] a')["href"] == "#round-c"
    assert not page.select_one('[data-next="opening"]')
    assert len(page.select("section[data-rounds] li[data-programme]")) == 5


def test_empty_subject_directory_stays_out_of_sitemap(tmp_path):
    urls = site.generate_subject_pages(tmp_path, BASE, {}, {}, {}, {}, {}, DAY, None)
    assert urls == [(BASE + "/guides/masters-application-deadlines/", None)]
    assert "noindex, follow" in (tmp_path / "subjects/index.html").read_text(
        encoding="utf8"
    )


def test_old_subject_link_recovers_after_a_round_expires(tmp_path):
    rows = [window("a"), window("b"), window("c", closesAt="2030-01-02")]

    def build(day):
        active = site.subject_windows(rows, PROGRAMMES, day)
        return dict(
            site.generate_subject_pages(
                tmp_path,
                BASE,
                active,
                {k: k for k in "abc"},
                PROGRAMMES,
                {},
                {},
                day,
                None,
            )
        )

    url = BASE + "/subjects/data-science/"
    assert url in build(DAY)
    assert url not in build(date(2030, 1, 3))
    directory = tmp_path / "subjects"
    hub = BeautifulSoup(
        (directory / "index.html").read_text(encoding="utf8"), "html.parser"
    )
    assert not hub.select('a[href="./data-science/"], form.subject-search')
    page = BeautifulSoup(
        (directory / "data-science/index.html").read_text(encoding="utf8"),
        "html.parser",
    )
    assert page.select_one('link[rel="canonical"]')["href"] == url
    assert "noindex" in page.select_one('meta[name="robots"]')["content"]
    assert page.select_one('a[href="../../?q=Data%20Science#application-board"]')
    assert not page.select('a[href*="#window-"], time')
    assert url in build(DAY)
