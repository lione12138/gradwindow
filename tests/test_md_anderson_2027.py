import pytest

from gradwindow.programme_adapters import md_anderson as md


def block(title, *items):
    return f"<h3>{title}</h3><ul>" + "".join(f"<li>{s}</li>" for s in items) + "</ul>"


def pages():
    return {
        md.CATALOG_URL: """
            <h3>Graduate Programs</h3>
            <a href="https://www.mdanderson.org/dgg"><h4>Diagnostic Genetics and Genomics</h4></a>
            <a href="https://www.mdanderson.org/dosimetry"><h4>M.S. in Medical Dosimetry</h4></a>
            <a href="https://www.mdanderson.org/rad"><h4>Radiologic Sciences</h4></a>
            <h3>M.S. Programs of Study</h3>
            <a href="https://gsbs.uth.edu/ms"><h4>Individualized MS Program in Biomedical Sciences</h4></a>
            <a href="https://gsbs.uth.edu/gc"><h4>Genetic Counseling</h4></a>
            <a href="https://gsbs.uth.edu/medphys/index.htm"><h4>Medical Physics</h4></a>
            <h3>Ph.D. Programs of Study</h3>
            <a href="https://gsbs.uth.edu/medphys/"><h4>Medical Physics</h4></a>
        """,
        md.DIAGNOSTIC_URL: block(
            "Fall 2027 Admission",
            "<b>Sept. 25, 2026</b> Applications open",
            "April 30, 2027 Priority applications deadline; late applications only if slots are available",
            "May 30, 2027 Applications close",
        ),
        md.DOSIMETRY_URL: block(
            "Spring 2027 Admission Process (Last Spring Admissions Cycle - only Fall Admissions starting Fall 2027)",
            "Accepting applications March 15, 2026",
            "Application deadline Aug. 1, 2026",
        )
        + block(
            "Fall 2027 Admission Process",
            "Accepting applications Dec. 1, 2026",
            "Application deadline March 15, 2027",
            "Applicant interviews May 2027",
        ),
        md.RADIOLOGIC_URL: block(
            "Spring 2027 Admission Process",
            "Accepting applications May 1-Sept. 30, 2026",
            "Applicant interviews Oct. 2026",
        ),
        md.GSBS_URL: """All degree-seeking programs only admit once a year for Fall admissions.
        <a href="https://apply.gsbs.uth.edu/apply">Apply Now</a>
        <table><tr><th>Applicant Type</th><th>Priority Deadline</th><th>Final Deadline</th></tr>
        <tr><td>Medical Physics PhD/SMS - All</td><td>N/A</td><td>November 15 (Priority &amp; Final Deadline)</td></tr>
        <tr><td>MS Genetic Counseling - All</td><td>November 1</td><td>December 1</td></tr>
        <tr><td>MS Biomedical Sciences - All</td><td>March 1</td><td>April 1</td></tr></table>""",
    }


def parse(source):
    catalog = md.MDAndersonAdapter().parse_catalog_from_fetcher(source.__getitem__)
    return {p.name: p for p in catalog.programmes}


def test_distinct_masters_sources_and_term_specific_periods():
    result = parse(pages())
    assert len(result) == 6
    dgg = result["Diagnostic Genetics and Genomics"]
    assert [(w.opens_at, w.closes_at) for w in dgg.windows] == [
        ("2026-09-25", "2027-04-30"),
        ("2026-09-25", "2027-05-30"),
    ]
    assert [
        (w.intake, w.opens_at, w.closes_at)
        for w in result["M.S. in Medical Dosimetry"].windows
    ] == [
        ("Spring 2027", "2026-03-15", "2026-08-01"),
        ("Fall 2027", "2026-12-01", "2027-03-15"),
    ]
    (rad,) = result["Radiologic Sciences"].windows
    assert (rad.opens_at, rad.closes_at) == ("2026-05-01", "2026-09-30")
    assert all(
        w.opens_at_basis == "official" and w.applicant_categories == ["all"]
        for p in result.values()
        for w in p.windows
    )
    assert result["Medical Physics"].source_url.endswith("index.htm")
    assert (
        result["Medical Physics"].application_url == "https://apply.gsbs.uth.edu/apply"
    )
    for name in [
        "Medical Physics",
        "Genetic Counseling",
        "Individualized MS Program in Biomedical Sciences",
    ]:
        assert not result[name].windows
    assert "December 1" in result["Genetic Counseling"].deadline_text


@pytest.mark.parametrize(
    ("key", "old", "new"),
    [
        (md.DIAGNOSTIC_URL, "Sept. 25, 2026", "September 2026"),
        (md.DIAGNOSTIC_URL, "May 30, 2027", "April 1, 2027"),
        (md.DIAGNOSTIC_URL, "April 30, 2027", "April 30, 2026"),
        (md.DOSIMETRY_URL, "Aug. 1, 2026", "Aug. 1, 2027"),
        (md.DOSIMETRY_URL, "Application deadline", "Interview deadline"),
        (md.RADIOLOGIC_URL, "Sept. 30, 2026", "Sept. 30, 2025"),
        (md.CATALOG_URL, "gsbs.uth.edu/ms", "example.org/ms"),
        (md.CATALOG_URL, "M.S. Programs of Study", "Ph.D. Programs of Study"),
    ],
)
def test_rejects_partial_stale_and_mislabelled_sections(key, old, new):
    source = pages()
    source[key] = source[key].replace(old, new)
    with pytest.raises(ValueError):
        parse(source)


def test_year_rollover_stays_within_each_intake():
    result = md._diagnostic_windows(
        block(
            "Fall 2028 Admission",
            "Sept. 8, 2027 Applications open",
            "April 18, 2028 Priority applications deadline",
            "May 29, 2028 Applications close",
        )
    )
    assert result[1].intake == "Fall 2028" and result[1].closes_at == "2028-05-29"


def test_dosimetry_allows_a_new_fall_only_cycle():
    result = md._dosimetry_windows(
        block(
            "Fall 2028 Admission Process",
            "Accepting applications December 5, 2027",
            "Application deadline March 18, 2028",
        )
    )
    assert len(result) == 1 and result[0].opens_at == "2027-12-05"
