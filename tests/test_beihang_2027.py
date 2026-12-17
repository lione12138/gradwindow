import pytest

from gradwindow.programme_adapters.beihang import GUIDE_URL, BeihangAdapter

_GUIDE = """
<h2>2027 Master Program for International Students</h2>
<p>Schedule</p>
<p>l Online Application Start Date: November 1, 2026</p>
<p>l Application Deadline: May 30, 2027</p>
<p>Notes: For the scholarship application deadlines, please refer to the
scholarship information for details.</p>
<p>l Registration Date: September, 2027</p>
<p>Major List</p>
<table>
<tr><td colspan="2">Nature Science and Engineering 理工类</td></tr>
<tr><td>School 学院</td><td>Major 专业</td></tr>
<tr><td>School of Materials Science and Engineering<br>材料科学与工程学院</td>
<td>Materials Science and
Engineering ●▲<br>材料科学与工程</td></tr>
<tr><td>School of Law 法学院</td><td>Legal Theory ● 法学理论</td></tr>
<tr><td rowspan="2">School of Foreign Languages 外国语学院</td>
<td>German Language and Literature<br>德语语言文学●☐</td></tr>
<tr><td>Russian Language and Literature ●△ 俄语语言文学</td></tr>
<tr><td>Institute for Advanced Studies in Humanities and Social Sciences
人文与社会科学高等研究院</td><td><span>P</span>hilosophy● 哲学</td></tr>
</table>
<p>Hangzhou International Campus杭州国际校园</p>
<table>
<tr><td>Beihang INSA Institute for Applied Sustainable Sciences and Technology
中法未来科技学院</td><td>Electronic Information▲ 电子信息</td></tr>
</table>
<table>
<tr><td colspan="2">杭州国际创新研究院 Hangzhou International Innovation Institute</td></tr>
<tr><td>Platform 平台</td><td>Major 专业</td></tr>
<tr><td>大飞机科创中心 COMAC-BUAA Aircraft Innovation Center (Hangzhou)</td>
<td rowspan="2"><p>电子信息▲</p><p>Electronic Information</p>
<p>能源动力▲</p><p>Energy and Power</p></td></tr>
<tr><td>天目山实验室 Tianmushan Laboratory</td></tr>
</table>
<p>Note: ● 中文授课 Taught in Chinese ▲ 英文授课 Taught in English
◆ 法文授课 Taught in French ☐ 德语授课 Taught in German △ 俄语授课 Taught in Russian</p>
<a href="majors.pdf">Major List including research directions</a>
"""


def test_beihang_uses_the_guide_tables_without_pdf_or_research_directions() -> None:
    def fetch(url: str) -> str:
        assert url == GUIDE_URL
        return _GUIDE

    catalog = BeihangAdapter(8, 8).parse_catalog_from_fetcher(fetch)
    *majors, group = catalog.programmes
    assert {major.name for major in majors} == {
        "Materials Science and Engineering",
        "Legal Theory",
        "German Language and Literature",
        "Russian Language and Literature",
        "Philosophy",
        "Electronic Information",
        "Energy and Power",
    }
    assert len({major.id for major in majors}) == 8
    assert all(not major.windows and major.source_url == GUIDE_URL for major in majors)
    assert {
        major.department for major in majors if major.name == "Electronic Information"
    } == {
        "Beihang INSA Institute for Applied Sustainable Sciences and Technology",
        "Hangzhou International Innovation Institute",
    }
    russian = next(m for m in majors if m.name.startswith("Russian"))
    assert russian.department == "School of Foreign Languages"
    assert "Chinese" in russian.deadline_text and "Russian" in russian.deadline_text
    assert group.id == BeihangAdapter.known_programme_window_scope_id
    (window,) = group.windows
    assert window.intake == "Autumn 2027"
    assert window.applicant_categories == ["international-students"]
    assert window.opens_at_basis == "official"
    assert window.opens_at == catalog.application_opens_at == "2026-11-01"
    assert window.closes_at == "2027-05-30"
    assert window.source_url == GUIDE_URL


@pytest.mark.parametrize(
    ("original", "replacement"),
    [
        ("2027 Master", "2026 Master"),
        ("September, 2027", "September, 2026"),
        ("November 1, 2026", "November 2026"),
        ("November 1, 2026", "November 1, 2027"),
        ("May 30, 2027", "May 30, 2026"),
        ("May 30, 2027", "May 30, 2027 Application Deadline: June 1, 2027"),
        ("Hangzhou International Campus", ""),
        ("Platform 平台", ""),
        ('rowspan="2"', 'rowspan="3"'),
        ("<p>Energy and Power</p>", ""),
        ("Legal Theory ●", "Legal Theory"),
        ("Taught in German", "Taught in English"),
    ],
)
def test_beihang_rejects_inconsistent_dates_and_broken_tables(
    original: str, replacement: str
) -> None:
    with pytest.raises(ValueError, match="Beihang"):
        BeihangAdapter(1, 20).parse_catalog_from_fetcher(
            lambda _url: _GUIDE.replace(original, replacement)
        )


def test_beihang_retains_catalogue_size_guard() -> None:
    with pytest.raises(ValueError, match="8 master's programmes"):
        BeihangAdapter().parse_catalog_from_fetcher(lambda _url: _GUIDE)
