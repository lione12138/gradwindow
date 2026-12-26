from __future__ import annotations

import json

import pytest

from gradwindow.programme_adapters.geneva import (
    APPLICATION_URL as GENEVA_APPLICATION_URL,
)
from gradwindow.programme_adapters.geneva import (
    CATALOG_URL as GENEVA_CATALOG_URL,
)
from gradwindow.programme_adapters.geneva import CATEGORY_URL, GenevaAdapter
from gradwindow.programme_adapters.kyushu import KyushuAdapter
from gradwindow.programme_adapters.nagoya import NagoyaAdapter
from gradwindow.programme_adapters.nthu import (
    ADMISSIONS_INDEX_URL,
    NTHUAdapter,
    _application_window,
    _degree_entries,
    _latest_admission_url,
)
from gradwindow.programme_adapters.queens_ontario import QueensOntarioAdapter


def test_queens_expands_masters_degrees_and_filters_joint_degrees() -> None:
    adapter = QueensOntarioAdapter()
    adapter.minimum_expected_programmes = 1
    programmes = adapter.parse_catalog(
        """<h3>Faculty of Arts and Science</h3><table>
        <tr><td><a href="/computing">Computing</a></td>
        <td>M.Sc., MA/JD, PhD, MEng (professional)</td></tr>
        </table>"""
    ).programmes

    assert [(item.name, item.degree_type) for item in programmes] == [
        ("Computing", "MEng"),
        ("Computing", "MSc"),
    ]
    assert all(item.faculty == "Faculty of Arts and Science" for item in programmes)


def test_geneva_uses_master_category_and_faculty_metadata() -> None:
    adapter = GenevaAdapter()
    adapter.minimum_expected_programmes = 1
    cards = json.dumps(
        [
            {
                "id": 540,
                "name": "Classical Archaeology",
                "categories": [273, 156],
                "path": (
                    "https://www.unige.ch/bachelor-master/en/masters/"
                    "classical-archaeology"
                ),
            },
            {
                "id": 999,
                "name": "Bachelor only",
                "categories": [272, 156],
                "path": "https://www.unige.ch/bachelor",
            },
        ]
    )
    categories = json.dumps(
        [
            {
                "title": "Faculty / Institute / Center",
                "values": [{"id": 156, "text": "Humanities"}],
            }
        ]
    )
    fetched = []

    def fetcher(url: str) -> str:
        fetched.append(url)
        return {
            GENEVA_CATALOG_URL: cards,
            CATEGORY_URL: categories,
            GENEVA_APPLICATION_URL: "Official enrollment conditions",
        }[url]

    programme = adapter.parse_catalog_from_fetcher(fetcher).programmes[0]

    assert programme.id == "geneva-master-540"
    assert programme.faculty == "Humanities"
    assert fetched == [GENEVA_CATALOG_URL, CATEGORY_URL, GENEVA_APPLICATION_URL]


def test_kyushu_carries_rowspanned_faculty_and_filters_doctoral_only() -> None:
    adapter = KyushuAdapter()
    adapter.minimum_expected_programmes = 1
    programmes = adapter.parse_catalog(
        """<table class="p-list__table">
        <tr><td><a href="school/">Graduate School of Science</a></td>
        <td>International Master's/Doctoral Program in Science</td><td>M/D</td></tr>
        <tr><td>International Doctoral Program</td><td>D</td></tr>
        <tr><td>Applied Science Master's Program</td><td>M</td></tr>
        </table>"""
    ).programmes

    assert len(programmes) == 2
    assert all(item.faculty == "Graduate School of Science" for item in programmes)


def test_nagoya_requires_mark_in_masters_column() -> None:
    adapter = NagoyaAdapter()
    adapter.minimum_expected_programmes = 1
    programmes = adapter.parse_catalog(
        """<table>
        <tr><td><a href="/masters">Economics</a></td><td>Economics</td>
        <td><img src="master.png"></td><td></td></tr>
        <tr><td><a href="/doctoral">Medical Science</a></td><td>Medicine</td>
        <td></td><td><img src="doctor.png"></td></tr>
        </table>"""
    ).programmes

    assert [item.name for item in programmes] == ["Economics"]


def test_nthu_parses_wrapped_pdf_entries_and_exact_shared_scope() -> None:
    assert _degree_entries(
        """Department of Mathematics Master of Science
        Institute of Technology Management Master of Business Administration in
        Technology Management
        International Intercollegiate Master Program"""
    ) == [
        ("Department of Mathematics", "Master of Science"),
        (
            "Institute of Technology Management",
            "Master of Business Administration in Technology Management",
        ),
        ("International Intercollegiate Master Program", "Master"),
    ]

    index = """<div class="card-body">
    <div>Spring 2027 Admission for International Degree Programs</div>
    <div>Application Period: August 3, 2026 – September 30, 2026</div>
    <a href="/en/article/210-admission"></a></div>"""
    article_url = _latest_admission_url(index)
    assert article_url == "https://apply.nthu.edu.tw/en/article/210-admission"
    window = _application_window(
        """<h1>Spring 2027 Admission for International Degree Programs</h1>
        <p>Application Period: August 3, 2026 – September 30, 2026</p>""",
        article_url,
    )
    adapter = NTHUAdapter()
    adapter.minimum_expected_programmes = 1
    catalog = adapter.parse_catalog(
        "Department of Mathematics Master of Science",
        window,
    )
    scope = next(
        item
        for item in catalog.programmes
        if item.id == "nthu-international-graduate-admissions"
    )

    assert catalog.application_opens_at == "2026-08-03"
    assert scope.windows[0].closes_at == "2026-09-30"
    assert scope.windows[0].applicant_categories == ["international-students"]
    assert ADMISSIONS_INDEX_URL == scope.application_url


def test_nthu_pdf_word_joins_do_not_merge_adjacent_programmes() -> None:
    assert _degree_entries(
        """Institute of Technology Management Master of Business Administration inTechnology Management
        Institute of Law for Science and Technology Master of Laws
        Graduate Institute of Art and Technology Master of Fine Arts in Science andTechnology
        Master’s Program in Political Economy, Taipei School of Economics and
        Political Science Master of Arts in Political Economy"""
    ) == [
        (
            "Institute of Technology Management",
            "Master of Business Administration in Technology Management",
        ),
        ("Institute of Law for Science and Technology", "Master of Laws"),
        (
            "Graduate Institute of Art and Technology",
            "Master of Fine Arts in Science and Technology",
        ),
        (
            "Master’s Program in Political Economy, Taipei School of Economics and Political Science",
            "Master of Arts in Political Economy",
        ),
    ]


def test_nthu_prefers_new_graduate_notice_and_limits_window_to_shared_scope() -> None:
    adapter = NTHUAdapter()
    adapter.minimum_expected_programmes = 1
    title = "【Admission】Fall 2027 Graduate Admission: Dec.15.2026 ~ Feb.25.2027"
    period = "Application Period: December 15, 2026 - February 25, 2027 (Taiwan Time)"
    deadline = "Application Deadline: 3:00 p.m., February 25, 2027"
    article = "https://apply.nthu.edu.tw/en/article/215-admission"
    pages = {
        adapter.catalog_url: "Department of Mathematics Master of Science",
        ADMISSIONS_INDEX_URL: f"""
        <div class="card-body"><div class="card-title">{title}</div>
        <div class="card-text">{period}</div><a href="/en/article/215-admission"></a></div>
        <div class="card-body"><div>Spring 2027 Admission for International Degree Programs</div>
        <div>Application Period: August 3, 2026 – September 30, 2026</div>
        <a href="/en/article/210-admission"></a></div>""",
        article: f"""
        <div class="l-article-item__title"><h2>{title}</h2></div>
        <div class="c-editor-content"><p>{period}</p>
        <p>NTHU International Student Online Application System</p>
        <p>{deadline}</p>
        <p>Enrollment Confirmation Deadline: June 15, 2027</p></div>""",
    }
    catalog = adapter.parse_catalog_from_fetcher(pages.__getitem__)
    [programme] = [item for item in catalog.programmes if item.windows]
    assert programme.id == "nthu-international-graduate-admissions"
    assert adapter.known_programme_window_scope_type == "programme-group"
    assert adapter.known_programme_window_scope_id == "nthu-master-admissions"
    [window] = programme.windows
    assert window.intake == "Fall 2027"
    assert window.applicant_categories == ["international-students"]
    assert (window.opens_at, window.closes_at) == ("2026-12-15", "2027-02-25")
    assert window.source_url == article
    assert window.opening_evidence == f"{title} {period}"
    assert window.closing_evidence == deadline
    with pytest.raises(ValueError, match="conflict"):
        _application_window(
            pages[article].replace("February 25, 2027</p>", "February 26, 2027</p>"),
            article,
        )


@pytest.mark.parametrize(
    "title",
    [
        "Fall 2027 Undergraduate Admission",
        "Fall 2027 Graduate Admission for Domestic Students",
        "Fall 2027 Graduate Admission: PhD only",
        "Fall 2027 Admission for Overseas Compatriot, Hong Kong and Macao Students",
        "Fall 2027 Admission Results for International Degree Programs",
    ],
)
def test_nthu_ignores_out_of_scope_titles_even_with_graduate_body_text(
    title: str,
) -> None:
    body = """<p>Application Period: December 15, 2026 - February 25, 2027</p>
    <p>See Fall 2027 Admission for International Degree Programs for Graduate Programs.</p>"""
    index = f"""<div class="card-body"><div class="card-title">{title}</div>
    {body}<a href="/en/article/212-admission"></a></div>"""
    with pytest.raises(ValueError, match="admissions index"):
        _latest_admission_url(index)
    with pytest.raises(ValueError, match="admissions article"):
        _application_window(
            f"<h1>{title}</h1>{body}",
            "https://apply.nthu.edu.tw/en/article/212-admission",
        )


def test_nthu_does_not_follow_external_article_or_accept_a_reversed_period() -> None:
    title = "Fall 2027 Graduate Admission"
    body = "Application Period: December 15, 2027 - February 25, 2027"
    with pytest.raises(ValueError, match="admissions index"):
        _latest_admission_url(
            f"""<div class="card-body"><div class="card-title">{title}</div>
            <p>{body}</p><a href="//example.org/en/article/preview"></a></div>"""
        )
    with pytest.raises(ValueError, match="reversed"):
        _application_window(
            f"<h1>{title}</h1><p>{body}</p>",
            "https://apply.nthu.edu.tw/en/article/215-admission",
        )
