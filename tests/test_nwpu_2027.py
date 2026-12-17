import pytest

from gradwindow.programme_adapters.nwpu import GUIDE_URL, NPUAdapter

CATALOGUE = "https://studyat.nwpu.edu.cn/info/1203/10691.htm"
GUIDE = """
<h2>2027 NPU Master Program Application Guide for International Students</h2>
<p>Fall Semester Intake Only.</p>
<p>2027 Master Major list:
<a href="../../info/1203/10691.htm">https://studyat.nwpu.edu.cn/info/1203/10691.htm</a>
</p>
<p>Application Period:</p>
<p>The first batch: November 1, 2026 - December <b>31</b>, 2026, 17:00 (GMT+8).</p>
<p>The second batch: January 1, 2027- &nbsp;February 28, 2027, 17:00 (GMT+8).</p>
<p>The third batch: March 1, 2027 - March 31, 2027, 17:00 (GMT+8).</p>
<p>The fourth batch: April 1, 2027 - April 30, 2027, 17:00 (GMT+8).</p>
<p>CSC Type B Scholarship application deadline is February 28, 2027.</p>
<p>Admission Requirements:</p>
<a href="/info/1192/10611.htm">English-speaking countries</a>
"""
MAJORS = """
<table>
<tr><td colspan="4">Master Majors for 2027 Intake</td></tr>
<tr><td>School</td><td>Major</td><td>Medium</td><td>Special requirement</td></tr>
<tr><td rowspan="2">公共政策与管理学院 School of Public Policy and Administration</td>
<td>公共管理 Public Administration</td><td>英文/中文 English/Chinese</td>
<td rowspan="2">HSK六级</td></tr>
<tr><td>法学 Science of Law</td><td>中文 Chinese</td></tr>
<tr><td>软件学院 School of Software</td>
<td>软件工程✭ Software Engineering✭</td><td>英文/中文 English/Chinese</td><td>/</td></tr>
</table>
<table><tr><td>PhD</td><td>Another subject</td><td>English</td><td>/</td></tr></table>
"""


def test_nwpu_selects_current_catalogue_and_uses_one_shared_schedule() -> None:
    pages = {GUIDE_URL: GUIDE, CATALOGUE: MAJORS}
    catalogue = NPUAdapter(3, 3).parse_catalog_from_fetcher(pages.__getitem__)
    *programmes, group = catalogue.programmes
    assert [item.name for item in programmes] == [
        "Public Administration",
        "Science of Law",
        "Software Engineering",
    ]
    assert programmes[0].faculty == programmes[1].faculty
    assert all(p.faculty and not p.department for p in catalogue.programmes)
    assert "English/Chinese" in programmes[0].deadline_text
    assert all(not p.windows and p.source_url == CATALOGUE for p in programmes)
    assert catalogue.application_opens_at == "2026-11-01"
    assert group.id == NPUAdapter.known_programme_window_scope_id
    assert [(w.opens_at, w.closes_at) for w in group.windows] == [
        ("2026-11-01", "2026-12-31"),
        ("2027-01-01", "2027-02-28"),
        ("2027-03-01", "2027-03-31"),
        ("2027-04-01", "2027-04-30"),
    ]
    assert all(
        w.intake == "Autumn 2027"
        and w.opens_at_basis == "official"
        and w.source_url == GUIDE_URL
        and w.applicant_categories == ["international-students"]
        for w in group.windows
    )


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("../../info", "https://example.com/info"),
        ("2027 Master Major", "2026 Master Major"),
        ("Fall Semester Intake Only.", ""),
        ("The second batch", "The first batch"),
        ("April 30, 2027", "April 30, 2028"),
        ("March 1, 2027", "February 28, 2027"),
        ("January 1, 2027", "January 2027"),
    ],
)
def test_nwpu_rejects_unverified_guide(before: str, after: str) -> None:
    pages = {GUIDE_URL: GUIDE.replace(before, after), CATALOGUE: MAJORS}
    with pytest.raises(ValueError, match="NPU"):
        NPUAdapter(3, 3).parse_catalog_from_fetcher(pages.__getitem__)


def test_nwpu_rejects_stale_or_truncated_catalogues() -> None:
    pages = {GUIDE_URL: GUIDE, CATALOGUE: MAJORS.replace("2027 Intake", "2026 Intake")}
    with pytest.raises(ValueError, match="NPU"):
        NPUAdapter(3, 3).parse_catalog_from_fetcher(pages.__getitem__)
    pages[CATALOGUE] = MAJORS
    with pytest.raises(ValueError, match="NPU"):
        NPUAdapter().parse_catalog_from_fetcher(pages.__getitem__)


def test_nwpu_checks_2027_school_and_language_totals_before_replacement() -> None:
    # Synthetic names keep the test compact while exercising the complete
    # 2027 list's dimensions, including identically named majors across schools.
    media = ["English"] * 32 + ["Chinese"] * 4 + ["English/Chinese"] * 6
    table = MAJORS.split('<tr><td rowspan="2">')[0]
    for i, medium in enumerate(media):
        table += (
            f"<tr><td>School of Test {i // 2}</td><td>Example {i % 2}</td>"
            f"<td>{medium}</td><td>/</td></tr>"
        )
    pages = {GUIDE_URL: GUIDE, CATALOGUE: table + "</table>"}
    result = NPUAdapter().parse_catalog_from_fetcher(pages.__getitem__)
    assert len({p.id for p in result.programmes}) == 43
    pages[CATALOGUE] = table.replace("English/Chinese", "English", 1) + "</table>"
    with pytest.raises(ValueError, match="NPU 2027"):
        NPUAdapter().parse_catalog_from_fetcher(pages.__getitem__)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ('rowspan="2"', 'rowspan="3"'),
        ("Science of Law", "Public Administration"),
        ("English/Chinese", "Unknown language"),
    ],
)
def test_nwpu_rejects_malformed_or_duplicate_rows(before: str, after: str) -> None:
    pages = {GUIDE_URL: GUIDE, CATALOGUE: MAJORS.replace(before, after)}
    with pytest.raises(ValueError, match="NPU"):
        NPUAdapter(3, 3).parse_catalog_from_fetcher(pages.__getitem__)
