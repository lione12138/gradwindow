import pytest

from gradwindow.programme_adapters.ntu_taiwan import (
    ADMISSIONS_URL,
    APPLICATION_URL,
    NTUTaiwanAdapter,
)

ROOT = f"{APPLICATION_URL}/requirement"
FEB = f"{ROOT}/dept.list/id/feb?lang=en"
SEP = f"{ROOT}/dept.list/id/sep?lang=en"
FEB_ENTRY = "2030 February Entry (Graduate programs only)"
SEP_ENTRY = "2030 September Entry"


def _card(title: str, period: str) -> str:
    return (
        f'<li class="info-card"><h5>{title}</h5>'
        f"<p>Application Period: {period}</p></li>"
    )


def _department(token: str, name: str, *serials: int) -> str:
    cells = "".join(
        f'<td data-degree="M"><a href="{ROOT}/dept.detail/id/{token}/degree_key/M/sn/{sn}">'
        f"{'Open' if sn else '-'}</a></td>"
        for sn in serials
    )
    return (
        '<tr class="js-degreeTr"><td class="js-college">Science</td>'
        f'<td data-degree="M" class="js-deptName">{name}</td>'
        '<td data-degree="D"><a href="/degree_key/D/sn/99">Open</a></td>'
        f"{cells}</tr>"
    )


def _pages():
    return {
        ADMISSIONS_URL: (
            f'<a href="{FEB}">{FEB_ENTRY}</a><a href="{SEP}">{SEP_ENTRY}</a>'
            + _card(FEB_ENTRY, "August 2 (11AM) – September 1, 2029 (4PM)")
            + _card(
                f"{SEP_ENTRY} (2nd Round)",
                "December 3, 2029 (11AM) – January 29, 2030 (4PM)",
            )
            + _card(
                f"{SEP_ENTRY} (1st Round)",
                "September 28 (11AM) – October 24, 2029 (4PM)",
            )
            + f"<h5>{SEP_ENTRY}</h5><p>Important dates</p>"
        ),
        FEB: (
            "<h1>2029/2030 Available Graduate Degree Programs</h1>"
            "<h4>First Round：2029-08-02~2029-09-01</h4>"
            "<table><thead><tr><td>College</td><td>Department</td>"
            "<td>First Round</td></tr></thead><tbody>"
            + _department("feb", "Physics", 10)
            + "</tbody></table>"
        ),
        SEP: (
            "<h1>2030/2031 Available Degree Programs</h1>"
            "<h4>First Round：2029-09-28~2029-10-24 &amp;nbspSecond Round：2029-12-03~2030-01-29</h4>"
            "<table><thead><tr><td>College</td><td>Department</td>"
            "<td>First Round</td><td>Second Round</td></tr></thead><tbody>"
            + _department("sep", "Physics", 0, 21)
            + _department("sep", "Music", 22, 0)
            + _department("sep", "Chemistry", 23, 24)
            + "</tbody></table>"
        ),
    }


def _parse(pages):
    return NTUTaiwanAdapter(1).parse_catalog_from_fetcher(pages.__getitem__)


def test_rounds_follow_distinct_cells_and_preserve_existing_ids():
    pages = _pages()
    pages[SEP] = pages[SEP].replace(
        "</tbody>", _department("sep", "Physics", 0, 21) + "</tbody>"
    )
    catalog = _parse(pages)
    assert catalog.application_opens_at is None
    chemistry, music, physics = catalog.programmes
    assert physics.id == "ntu-international-master-10"
    assert len(physics.windows) == 2
    feb, second = physics.windows
    assert (feb.intake, feb.round) == (
        "February 2030",
        "International application round",
    )
    assert (second.intake, second.round) == (
        "September 2030",
        "International applications round 2",
    )
    assert (second.opens_at, second.closes_at) == ("2029-12-03", "2030-01-29")
    assert second.opening_evidence == "2030 September Entry (2nd Round)"
    assert "December 3, 2029 (11AM) – January 29, 2030 (4PM)" in second.closing_evidence
    assert "/degree_key/M/sn/21" in second.closing_evidence
    assert second.source_url == ADMISSIONS_URL
    assert len(music.windows) == 1
    assert music.windows[0].closes_at == "2029-10-24"
    assert [w.round for w in chemistry.windows] == [
        "International applications round 1",
        "International applications round 2",
    ]


def test_existing_identity_does_not_carry_forward_old_windows():
    pages = _pages()
    pages[ADMISSIONS_URL] = (
        pages[ADMISSIONS_URL]
        .replace(f'<a href="{FEB}">{FEB_ENTRY}</a>', "")
        .replace(_card(FEB_ENTRY, "August 2 (11AM) – September 1, 2029 (4PM)"), "")
    )
    adapter = NTUTaiwanAdapter(1)
    adapter.prepare_discovery(
        {"programmes": {"previous-id": {"faculty": "Science", "department": "Physics"}}}
    )
    catalog = adapter.parse_catalog_from_fetcher(pages.__getitem__)
    physics = next(p for p in catalog.programmes if p.id == "previous-id")
    assert [w.intake for w in physics.windows] == ["September 2030"]


def test_quota_link_must_identify_the_same_semester_and_round():
    pages = _pages()
    quota = "dept.group.quota/id/sep/fsemester/1/fbatch/2/degree_key/M/org_dept_id/31"
    pages[SEP] = (
        pages[SEP]
        .replace("dept.detail/id/sep/degree_key/M/sn/21", quota)
        .replace(">Physics<", ">Physics (Click for each division)<")
    )
    physics = _parse(pages).programmes[-1]
    assert physics.id == "ntu-international-master-10"
    assert quota in physics.windows[-1].closing_evidence
    pages[SEP] = pages[SEP].replace("fbatch/2", "fbatch/1")
    with pytest.raises(ValueError, match="mismatched directory round"):
        _parse(pages)


@pytest.mark.parametrize(
    ("source", "old", "new"),
    [
        (ADMISSIONS_URL, "December 3, 2029", "December 4, 2029"),
        (ADMISSIONS_URL, "December 3, 2029", "December 3"),
        (ADMISSIONS_URL, "January 29, 2030", "January 29"),
        (ADMISSIONS_URL, "2nd Round", "1st Round"),
        (ADMISSIONS_URL, SEP, "https://outside.invalid/requirement/dept.list/id/sep"),
        (
            ADMISSIONS_URL,
            "Application Period: September",
            "Scholarship deadline: September",
        ),
        (SEP, "2030/2031", "2029/2030"),
        (SEP, "2030-01-29", "2030-02-01"),
        (SEP, "<td>Second Round</td>", ""),
        (SEP, "/id/sep/degree_key/M/sn/21", "/id/feb/degree_key/M/sn/21"),
        (SEP, "degree_key/M/sn/21", "degree_key/D/sn/21"),
        (SEP, "degree_key/M/sn/21", "degree_key/M/sn/22"),
        (SEP, "degree_key/M/sn/24", "degree_key/M/sn/23"),
        (SEP, "</tbody>", _department("sep", "Physics", 0, 81) + "</tbody>"),
    ],
)
def test_unconfirmed_or_ambiguous_round_fails_closed(source, old, new):
    pages = _pages()
    pages[source] = pages[source].replace(old, new)
    with pytest.raises(ValueError, match="NTU"):
        _parse(pages)


def test_enough_other_entries_cannot_hide_a_truncated_round():
    pages = _pages()
    pages[SEP] = pages[SEP].replace("/sn/21", "/sn/0").replace("/sn/24", "/sn/0")
    with pytest.raises(ValueError, match="September 2030 round 2.+expected at least 1"):
        _parse(pages)


def test_linked_february_directory_requires_its_own_full_schedule():
    pages = _pages()
    pages[FEB] = pages[FEB].replace("<h4>First Round：2029-08-02~2029-09-01</h4>", "")
    with pytest.raises(ValueError, match="directory dates disagree"):
        _parse(pages)
