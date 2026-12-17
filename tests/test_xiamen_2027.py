import pytest

from gradwindow.programme_adapters.xiamen import (
    CHINESE_CATALOG_URL,
    ENGLISH_CATALOG_URL,
    GUIDE_URL,
    XiamenAdapter,
)

_GUIDE = """
<h1>2027 Admission Guide of Xiamen University for Master's Programs</h1>
<p>II. Application Timeline</p>
<table>
<tr><td>Start Time</td><td>Deadline</td><td>Scholarship Category</td></tr>
<tr><td rowspan="5">Dec. 1, 2026</td><td>Feb 20, 2027</td>
<td>Chinese Government Scholarships</td></tr>
<tr><td rowspan="3">Apr. 30, 2027</td><td>Fujian Provincial Government Scholarship</td></tr>
<tr><td>Sustainable Coastal Development Scholarship of Xiamen University</td></tr>
<tr><td>Xiamen University Scholarship for New Students</td></tr>
<tr><td>May 31, 2027</td><td>Self-funded</td></tr>
</table>
<p>NOT applicable to Type A CSC scholarships and International Chinese Language
Teachers Scholarship.</p>
"""
_TABLE = """
<h1>2027 XMU Chinese-Medium Master's Programs</h1>
<table><tr><th>No.</th><th>Location</th><th>Programs</th><th>Colleges/Schools</th>
<th>Departments</th><th>Code</th><th>Programs/Majors</th><th>Medium of Instructions</th>
<th>Duration</th><th>Mode</th><th>Contact Information</th></tr>
<tr><td>1</td><td rowspan="2">Siming Campus</td><td rowspan="2">Master</td>
<td rowspan="2">School of Law</td><td rowspan="2">School of Law</td>
<td>030109</td><td>International Law</td><td rowspan="2">Chinese</td>
<td rowspan="2">3</td><td rowspan="2">Full-time</td><td rowspan="2">Admissions</td></tr>
<tr><td>2</td><td>030105</td><td>Civil and Commercial Law</td></tr></table>
"""


def _parse(table: str = _TABLE, guide: str = _GUIDE):
    pages = {
        GUIDE_URL: guide,
        CHINESE_CATALOG_URL: table,
        ENGLISH_CATALOG_URL: _TABLE.replace("Chinese", "English"),
    }
    return XiamenAdapter(4, 4).parse_catalog_from_fetcher(pages.__getitem__)


def test_xiamen_expands_all_columns_and_keeps_funding_scopes_separate():
    catalog = _parse()
    *items, group = catalog.programmes
    assert len({item.id for item in items}) == 4
    assert all(item.faculty == "School of Law" and not item.windows for item in items)
    assert all("0301" in item.id for item in items)
    assert catalog.application_opens_at == "2026-12-01"
    assert [(w.opens_at, w.intake) for w in group.windows] == [
        ("2026-12-01", "Autumn 2027")
    ] * 5
    assert [w.closes_at for w in group.windows] == [
        "2027-02-20",
        "2027-04-30",
        "2027-04-30",
        "2027-04-30",
        "2027-05-31",
    ]
    assert "excluding Type A" in group.windows[0].round
    assert group.windows[-1].round == "Self-funded"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("2027 XMU", "2026 XMU"),
        ("<td>2</td>", "<td>3</td>"),
        ("030105", "n/a"),
        ('rowspan="2"', 'rowspan="3"'),
        (">Chinese</td>", ">English</td>"),
    ],
)
def test_xiamen_rejects_incomplete_or_mismatched_catalogues(before, after):
    with pytest.raises(ValueError, match="Xiamen"):
        _parse(table=_TABLE.replace(before, after))


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("May 31, 2027", "May 2027"),
        ("Feb 20, 2027", "Feb 20, 2026"),
        ("Dec. 1, 2026", "Dec. 1, 2027"),
        ('rowspan="3"', 'rowspan="2"'),
        ("NOT applicable", "Applicable"),
        ("Self-funded", "Other"),
    ],
)
def test_xiamen_rejects_ambiguous_timeline(before, after):
    with pytest.raises(ValueError, match="Xiamen"):
        _parse(guide=_GUIDE.replace(before, after))
