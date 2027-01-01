import json
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from gradwindow import site
from gradwindow.application_guides import (
    CHECKLIST,
    DATA_SCIENCE,
    PROGRAMME_GUIDE_LINKS,
    comparison_guide,
    school_guide_link,
)
from gradwindow.io import read_json
from gradwindow.paths import PROGRAMS_PATH, UNIVERSITIES_PATH
from gradwindow.programme_guides import COMPARISONS
from gradwindow.subject_preparation import PREPARATION
from gradwindow.subject_topics import TOPICS, topic_for_programme


def test_guides_are_standalone_and_school_links_reach_the_right_section(tmp_path):
    base = "https://example.org"
    urls = dict(site.generate_application_guides(tmp_path, base, "abcd"))
    guides = [CHECKLIST, DATA_SCIENCE, *map(comparison_guide, COMPARISONS)]
    hub = f"{base}/guides/"
    assert set(urls) == {hub, *(f"{hub}{g.slug}/" for g in guides)}
    assert urls[hub] == max(g.reviewed for g in guides)
    directory = BeautifulSoup(
        (tmp_path / "guides/index.html").read_text(encoding="utf8"), "html.parser"
    )
    assert directory.select_one('link[rel="canonical"]')["href"] == hub
    jumps = directory.select('nav[aria-label="Browse guides"] a')
    groups = directory.select("section[id]:has(.guide-list)")
    assert [a["href"] for a in jumps] == ["#" + group["id"] for group in groups]
    assert directory.select_one('#area-engineering a[href*="civil-engineering-"]')
    assert directory.select_one('#area-health a[href*="public-health-"]')
    assert directory.select_one('#area-science a[href*="statistics-"]')
    assert directory.select_one('#area-society a[href*="public-policy-"]')
    for item in COMPARISONS:
        card = directory.select_one(f'.guide-list a[href="./{item.slug}/"]').parent
        names = dict.fromkeys(course.school_label for course in item.programmes)
        assert card.small.get_text() == " · ".join(names)
    assert (
        directory.select_one('link[rel="stylesheet"]')["href"] == "../styles.css?v=abcd"
    )
    destinations = [urljoin(hub, a["href"]) for a in directory.select(".guide-list a")]
    assert sorted(destinations) == sorted(
        (urls.keys() - {hub}) | {f"{hub}masters-application-deadlines/"}
    )
    pages = {}
    for guide in guides:
        path = f"guides/{guide.slug}/"
        url = f"{base}/{path}"
        page = BeautifulSoup(
            (tmp_path / path / "index.html").read_text(encoding="utf8"), "html.parser"
        )
        pages[guide.slug] = page
        assert urls[url] == guide.reviewed == page.time["datetime"]
        assert page.select_one('link[rel="canonical"]')["href"] == url
        assert (
            page.select_one('link[rel="stylesheet"]')["href"]
            == "../../styles.css?v=abcd"
        )
        assert page.h1.text == guide.title
        assert len(guide.description) in range(120, 181)
        assert "noindex" not in page.select_one('meta[name="robots"]')["content"]
        graph = json.loads(page.select_one('script[type="application/ld+json"]').string)
        assert graph[0]["@type"] == "WebPage"
        assert graph[0]["dateModified"] == guide.reviewed
        assert graph[1]["itemListElement"][-2]["item"] == hub
        assert graph[1]["itemListElement"][-1]["item"] == url
        assert not page.select("script[src], [data-rounds], [data-windows]")
        ids = [element["id"] for element in page.select("[id]")]
        assert len(ids) == len(set(ids))
        for link in page.select(".guide-nav a, .guide-options a"):
            assert page.select_one(link["href"]).name == "section"

    for school, guide, fragment, domain in (
        ("stanford-university", CHECKLIST, "stanford", "gradadmissions.stanford.edu"),
        ("university-of-oxford", CHECKLIST, "oxford", "www.ox.ac.uk"),
        ("university-of-british-columbia", CHECKLIST, "ubc", "www.grad.ubc.ca"),
        ("university-of-helsinki", DATA_SCIENCE, "helsinki", "www.helsinki.fi"),
        (
            "eth-zurich-swiss-federal-institute-of-technology",
            DATA_SCIENCE,
            "eth",
            "ethz.ch",
        ),
        ("ucl-university-college-london", DATA_SCIENCE, "ucl", "www.ucl.ac.uk"),
    ):
        link = BeautifulSoup(school_guide_link(school), "html.parser").a["href"]
        target = urljoin(f"{base}/university/{school}/", link)
        assert target == f"{base}/guides/{guide.slug}/#{fragment}"
        section = pages[guide.slug].select_one("#" + fragment)
        assert section.select_one(f'.guide-sources a[href^="https://{domain}/"]')
    assert not school_guide_link("university-of-the-arts-helsinki")


def test_comparisons_cite_official_domains_and_link_back_to_each_programme():
    domains = {
        row["id"]: row["officialDomains"]
        for row in read_json(UNIVERSITIES_PATH)["universities"]
    }
    for item in COMPARISONS:
        page = BeautifulSoup(comparison_guide(item).body, "html.parser")
        link = page.select_one('a[href="#example"]')
        assert link.text == item.question
        assert page.select_one(link["href"] + " h2").text == item.question
        assert page.select_one("#example p").text == item.example
        assert not page.select('a[href*="#round-"], a[href*="#window-"], time')
        assert [a["href"] for a in page.select(".guide-options a")] == [
            f"#{p.anchor}" for p in item.programmes
        ]
        for course in item.programmes:
            school = course.university
            section = page.select_one(f"#{course.anchor}")
            assert section.h2.text == course.name
            assert section.select_one(f'a[href="../../university/{school}/"]')
            sources = section.select('.guide-sources a[href^="https://"]')
            assert len(sources) == len(course.sources) > 0
            for link in sources:
                host = urlsplit(link["href"]).hostname
                assert any(host == d or host.endswith("." + d) for d in domains[school])
            target = f"../../guides/{item.slug}/#{course.anchor}"
            links = BeautifulSoup(school_guide_link(school), "html.parser")
            assert len(links.select(f'a[href="{target}"]')) == 1
        for slug in item.subjects:
            assert page.select_one(f'a[href="../../subjects/{slug}/"]')
            subject = BeautifulSoup(site.subject_preparation(slug), "html.parser")
            assert subject.select_one(f'a[href="../../guides/{item.slug}/"]')


def test_tracker_links_identify_the_specific_programme_and_school():
    catalog = {p["id"]: p for p in read_json(PROGRAMS_PATH)["programs"]}
    matched = set()
    for guide in COMPARISONS:
        for course in guide.programmes:
            if not course.tracker_id:
                continue
            key = (course.university, course.tracker_id)
            assert key not in matched
            matched.add(key)
            programme = catalog[course.tracker_id]
            assert programme["universityId"] == course.university
            assert topic_for_programme(programme["name"]) in guide.subjects
            link = BeautifulSoup(PROGRAMME_GUIDE_LINKS[key], "html.parser").a
            assert link["href"] == f"../../guides/{guide.slug}/#{course.anchor}"
    assert matched == PROGRAMME_GUIDE_LINKS.keys()


def test_berkeley_architecture_routes_have_distinct_materials_and_sources():
    school = "university-of-california-berkeley-ucb"
    march = PROGRAMME_GUIDE_LINKS[school, "berkeley-20342-architecture-march"]
    ms = PROGRAMME_GUIDE_LINKS[school, "berkeley-40604-architecture-ms"]
    assert "#berkeley-march" in march
    assert "#berkeley-ms" in ms
    item = next(g for g in COMPARISONS if g.subjects == ("architecture",))
    page = BeautifulSoup(comparison_guide(item).body, "html.parser")
    assert "15 MB" in page.select_one("#berkeley-march").text
    assert "writing sample" in page.select_one("#berkeley-ms").text
    assert page.select_one('#berkeley-ms a[href$="/master-of-science"]')
    assert page.select_one('#berkeley-march a[href$="/master-of-architecture"]')


def test_examples_preserve_scope_and_never_become_application_deadlines():
    page = BeautifulSoup(CHECKLIST.body, "html.parser")
    assert len(page.select("#checklist label input[type=checkbox]")) == 5
    assert not page.select("form, input[name], script")
    assert "all three letters" in page.select_one("#stanford").text
    assert "Register three" in page.select_one("#oxford").text
    assert "when you submit" in page.select_one("#ubc").text
    data = BeautifulSoup(DATA_SCIENCE.body, "html.parser")
    assert data.select_one('#helsinki a[href^="https://opintopolku.fi/"]')
    assert [li.strong.text for li in data.select("#helsinki li")] == [
        "15 credits",
        "5 credits",
        "10 credits",
    ]
    assert "Swiss bachelor’s degrees" in data.select_one("#eth").text
    assert "need a visa" in data.select_one("#ucl").text
    assert data.select_one('a[href="../../subjects/data-science/"]')
    assert not data.select('a[href*="#window-"], a[href*="#round-"], time')


def test_all_subjects_have_individual_preparation_questions():
    assert PREPARATION.keys() == TOPICS.keys()
    assert len({question for question, _ in PREPARATION.values()}) == len(TOPICS)
    assert len({tip for _, tip in PREPARATION.values()}) == len(TOPICS)
    for slug, (question, tip) in PREPARATION.items():
        page = BeautifulSoup(site.subject_preparation(slug), "html.parser")
        assert page.select_one(".subject-preparation summary").text == question
        assert page.details.p.text == tip
        assert page.details.a["href"] == f"../../guides/{CHECKLIST.slug}/"
        example = page.select_one(f'a[href="../../guides/{DATA_SCIENCE.slug}/"]')
        assert bool(example) == (slug == "data-science")
