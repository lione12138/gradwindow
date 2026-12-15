import pytest

from gradwindow.programme_adapters.bit import APPLICATION_URL, GUIDE_URL, BITAdapter

_GUIDE = """
<p>2027 International Students Admission Book</p><p>Graduate Programs</p>
<p>Application Period: October 15<sup>th</sup>, 2026 to June 1<sup>st</sup>, 2027</p>
<p>Chinese Government Scholarship (CSC)</p>
<p>1. University Program (Type B)</p>
<p>Application Period</p>
<p>October 15th, 2026 to February 15th, 2027 (For CSC applicants, first round)</p>
<p>February 16th, 2027 to April 15th, 2027 (For CSC applicants, second round)</p>
<p>2. Bilateral Program (Type A)</p>
<p>Beijing Government Scholarship (Beijing Campus Only)</p>
<p>Application Deadline: May 1st, 2027</p>
<p>2027 Graduate Programs for International Students</p><p>(Beijing Campus)</p>
<table>
<tr><td>School</td><td>Major</td><td>Master/Ph.D.</td><td>Language</td></tr>
<tr><td rowspan="2">School of Automation</td>
<td rowspan="2">Control Science and Engineering</td><td>Master</td><td>EN</td></tr>
<tr><td>Ph.D.</td><td>CH/EN</td></tr>
<tr><td>School of Global Governance</td><td>Law</td><td>Ph.D.</td><td>CH/EN</td></tr>
<tr><td rowspan="2">School of Law</td><td rowspan="2">Law</td>
<td rowspan="2">Master Ph.D.</td><td rowspan="2">CH/EN</td></tr><tr></tr>
<tr><td>School of Aerospace Engineering</td><td>Mechanics</td>
<td>Master Ph.D.</td><td>CH/EN</td></tr>
<tr><td>School of Mechatronical Engineering</td><td>Mechanics</td>
<td>Master Ph.D.</td><td>CH/EN</td></tr>
</table>
<p>2027 Graduate Programs for International Students</p><p>(Zhuhai Campus)</p>
<table>
<tr><td>Domain</td><td>Major</td><td>Master/<br>Ph.D.</td><td>Language</td></tr>
<tr><td rowspan="2">Marine Science and Technology Domain</td><td>Mechanics</td>
<td rowspan="2">Master Ph.D.</td><td rowspan="2">CH</td></tr>
<tr><td>Control Science and Engineering</td></tr>
</table>
"""


def _catalogue(html: str = _GUIDE):
    return BITAdapter(minimum_expected_programmes=5).parse_catalog_from_fetcher(
        {GUIDE_URL: html}.__getitem__
    )


def test_bit_reads_both_campuses_and_only_the_masters_language_cells() -> None:
    catalog = _catalogue()
    programmes = {item.id: item for item in catalog.programmes[:-1]}
    assert len(programmes) == 5
    assert all(item.source_url == GUIDE_URL for item in programmes.values())
    assert all(item.application_url == APPLICATION_URL for item in programmes.values())
    assert all(not item.windows for item in programmes.values())
    assert programmes["bit-beijing-campus-law-master"].department == "School of Law"
    mechanics = programmes["bit-beijing-campus-mechanics-master"]
    assert "Aerospace Engineering" in mechanics.department
    assert "Mechatronical Engineering" in mechanics.department
    assert "Chinese and English" in mechanics.name
    control = "control-science-and-engineering-master"
    assert "English-taught" in programmes[f"bit-beijing-campus-{control}"].name
    assert "Chinese-taught" in programmes[f"bit-zhuhai-campus-{control}"].name


def test_bit_reads_both_explicit_type_b_rounds_without_extending_other_awards() -> None:
    scope = _catalogue().programmes[-1]
    assert scope.id == "bit-international-graduate-admissions"
    assert {w.intake for w in scope.windows} == {"2027 intake"}
    assert {w.opens_at_basis for w in scope.windows} == {"official"}
    assert [(w.opens_at, w.closes_at) for w in scope.windows] == [
        ("2026-10-15", "2027-06-01"),
        ("2026-10-15", "2027-02-15"),
        ("2027-02-16", "2027-04-15"),
    ]
    assert all("Type B" in w.round for w in scope.windows[1:])
    assert all(
        w.applicant_categories == ["chinese-government-scholarship"]
        for w in scope.windows[1:]
    )


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("(Zhuhai Campus)", "(Beijing Campus)"),
        ("2027 Graduate Programs", "2026 Graduate Programs"),
        ("June 1<sup>st</sup>, 2027", "June 1<sup>st</sup>, 2028"),
        ('rowspan="2">Marine Science', 'rowspan="1">Marine Science'),
        ("<td>EN</td>", "<td>unknown</td>"),
    ],
)
def test_bit_rejects_mismatched_or_malformed_programme_tables(
    before: str, after: str
) -> None:
    with pytest.raises(ValueError):
        _catalogue(_GUIDE.replace(before, after))
