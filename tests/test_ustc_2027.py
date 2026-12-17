import pytest

from gradwindow.io import read_json
from gradwindow.paths import PROGRAMS_PATH
from gradwindow.programme_adapters import ustc

GUIDE = """
USTC offers 70 master’s programs for international students.
Applicants must be non-Chinese citizens
<a href="https://isa.ustc.edu.cn/#/">Apply Now</a>
<a href="/wp-content/uploads/ch.pdf">2027 Master’s Programs for International Students at USTC (Chinese-Taught)</a>
<a href="/wp-content/uploads/en.pdf">2027 Master’s Programs for International Students at USTC (English-Taught)</a>
<a href="https://ic.ustc.edu.cn/?abroad=ustc-fellowship-for-masters-programs">Scholarships</a>
<table>
<tr><th>Application Stage</th><th>Schedule</th><th>Key Information</th></tr>
<tr><td>Online Application</td><td>October 25, 2026–March 31, 2027</td><td>Apply</td></tr>
<tr><td>Online Assessment</td><td>January–April 2027</td><td>Interviews</td></tr>
</table>
"""
FELLOWSHIPS = """
<a href="https://isa.ustc.edu.cn/#/">USTC Online Application System</a>
Type A: CAS-ANSO Scholarship. Type B: Chinese Government Scholarship. Type C: USTC Scholarship.
Type A I. Scholarship Coverage
2027 USTC Admission for International Master’s Programs
Application Time : November 17, 2026 — February 28, 2027
Type B I. Scholarship Coverage
2027 USTC Admission for International Master’s Programs
Application Time: October 25, 2026 — January 20, 2027
Type C I. Scholarship Coverage
2027 USTC Admission for International Master’s Programs
Application Time: November 17, 2026 — February 28, 2027
"""


def test_public_ustc_names_do_not_contain_an_entire_discipline_table():
    names = [
        p["name"]
        for p in read_json(PROGRAMS_PATH)["programs"]
        if p["universityId"] == ustc.USTCAdapter.university_id
    ]
    header = "First-level discipline Second-level discipline"
    assert sum(header in name for name in names) == 0


def _pdf(url):
    header = [
        "Major (First-level discipline)",
        "专业（一级学科）",
        "Research Field",
        "研究方向",
    ]
    if url.endswith("ch.pdf"):
        medium = "Chinese"
        rows = [
            ["Mathematics", "数学", "Fundamental Mathematics", "基础数学"],
            [None, None, "Applied Mathematics", "应用数学"],
            ["Astronomy", "天文学", "Astrophysics", "天体物理"],
        ]
    else:
        medium = "English"
        rows = [
            ["Astronomy", "天文学", "Astrophysics", "天体物理"],
            [
                "Master of Business Administration (MBA)*",
                "工商管理*",
                "Master of Business Administration (MBA)*",
                "工商管理*",
            ],
        ]
    note = [
        "注意事项：Note: Applicants applying to programs marked with an asterisk (*) in the list must have obtained their bachelor’s degree before August31, 2024.",
        None,
        None,
        None,
    ]
    return (
        f"2027 List of Master's Programs for International Students at USTC (Taught in {medium})",
        [[header, *rows, note]],
    )


def _parse(monkeypatch, guide=GUIDE, awards=FELLOWSHIPS, pdf=_pdf):
    monkeypatch.setattr(ustc, "_PAGE_ROWS", {"Chinese": [3], "English": [2]})
    monkeypatch.setattr(ustc, "_fetch_pdf", pdf)
    pages = {
        ustc.GUIDE_URL: guide.replace("70 master", "4 master"),
        ustc.FELLOWSHIP_URL: awards,
    }
    adapter = ustc.USTCAdapter()
    adapter.minimum_expected_programmes = 4
    return adapter.parse_catalog_from_fetcher(pages.__getitem__)


def test_ustc_preserves_ids_across_merged_major_cells_and_bilingual_fields(monkeypatch):
    *programmes, group = _parse(monkeypatch).programmes
    assert [p.name for p in programmes] == [
        "Astronomy: Astrophysics",
        "Master of Business Administration (MBA)",
        "Mathematics: Applied Mathematics",
        "Mathematics: Fundamental Mathematics",
    ]
    assert programmes[0].id == "ustc-astronomy-astrophysics-master"
    assert "Chinese and English" in programmes[0].deadline_text
    assert "August 31, 2024" in programmes[1].deadline_text
    assert all(not p.windows for p in programmes)
    assert group.id == ustc.USTCAdapter.known_programme_window_scope_id
    assert [(w.opens_at, w.closes_at) for w in group.windows] == [
        ("2026-10-25", "2027-03-31"),
        ("2026-11-17", "2027-02-28"),
        ("2026-10-25", "2027-01-20"),
        ("2026-11-17", "2027-02-28"),
    ]
    assert all(w.opens_at_basis == "official" for w in group.windows)
    assert group.windows[2].applicant_categories == ["chinese-government-scholarship"]
    assert group.windows[3].source_url == ustc.FELLOWSHIP_URL


@pytest.mark.parametrize(
    "guide,awards",
    [
        (GUIDE.replace("2027 Master", "2026 Master", 1), FELLOWSHIPS),
        (
            GUIDE.replace("/wp-content/uploads/ch.pdf", "https://other.example/ch.pdf"),
            FELLOWSHIPS,
        ),
        (GUIDE.replace("70 master", "71 master"), FELLOWSHIPS),
        (GUIDE.replace("October 25,", "October"), FELLOWSHIPS),
        (GUIDE.replace("March 31, 2027", "March 31, 2026"), FELLOWSHIPS),
        (GUIDE, FELLOWSHIPS.replace("Type B I.", "Type C I.")),
        (GUIDE, FELLOWSHIPS.replace("January 20, 2027", "January 2027")),
    ],
)
def test_ustc_rejects_inconsistent_sources(monkeypatch, guide, awards):
    with pytest.raises(ValueError):
        _parse(monkeypatch, guide, awards)


@pytest.mark.parametrize("change", ["year", "short", "orphan", "header", "duplicate"])
def test_ustc_checks_both_directories(monkeypatch, change):
    def pdf(url):
        title, pages = _pdf(url)
        if change == "year":
            title = title.replace("2027", "2026")
        elif change == "short":
            pages[0].pop(1)
        elif change == "orphan":
            pages[0][1][:2] = [None, None]
        elif change == "header":
            pages[0][0][2] = "Supervisor"
        else:
            pages[0][2] = pages[0][1]
        return title, pages

    with pytest.raises(ValueError):
        _parse(monkeypatch, pdf=pdf)
