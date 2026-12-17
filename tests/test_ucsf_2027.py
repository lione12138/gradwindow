from __future__ import annotations

import pytest

from gradwindow.http_client import FetchFailure
from gradwindow.models import Programme
from gradwindow.programme_adapters import ucsf as u
from gradwindow.programme_discovery import _candidate_record

INDEX = """<main><div class="az_sitemap">
<a href="/programs/ai-comp-drug-discovery-development/">Artificial Intelligence and Computational Drug Discovery and Development (MS)</a>
<a href="/programs/global-health-sciences-ms/">Global Health Sciences (MS)</a>
<a href="/programs/global-health-sciences-phd/">Global Health Sciences (PhD)</a>
<a href="/programs/atcr-certificate/">Advanced Training in Clinical Research (Certificate)</a>
</div></main>"""
APPLY = """<select><optgroup label="Doctoral"></optgroup><option>Nursing, PhD</option>
<optgroup label="Master's"></optgroup>
<option>AI and Computational Drug Discovery and Development, MS</option>
<option>Global Health Sciences, MS</option><option>Global Health Sciences, MS (Part-time)</option>
<optgroup label="Summer Program"></optgroup><option>Internship</option></select>"""
GLOBAL = """<a href="https://gradapp.ucsf.edu/register/apply">Apply Now</a>
Master of Science in Global Health
<h2>Timeline</h2> September 1, 2026 Application opens for the 2027-2028 academic year
February 15, 2027 Priority deadline for merit and holistic scholarship consideration
April 1, 2027 Application deadline September 2027 Admitted students begin courses"""
TABLE = """<h2>Master’s Programs</h2>
<table><tr><th>Program Name</th><th>Entry Term</th><th>Open Date<sup>1</sup></th><th>Close Date<sup>2</sup></th></tr>
<tr><td>AI and Computational Drug Discovery and Development MS</td><td>Summer ʼ27</td><td>Tuesday, September 1, 2026</td><td>Tuesday, December 1, 2026</td></tr>
<tr><td>Global Health Sciences MS</td><td>Fall ʼ27</td><td>Tuesday, September 15, 2026</td><td>Wednesday, June 30, 2027</td></tr>
<tr><td>Global Health Sciences MS (Part-time)</td><td>Fall ʼ27</td><td>Tuesday, September 15, 2026</td><td>Wednesday, June 30, 2027</td></tr>
</table>"""


def _parse(index=INDEX, form=APPLY, timeline=TABLE, global_page=GLOBAL):
    pages = {
        u.CATALOG_URL: index,
        u.APPLICATION_URL: form,
        u.TIMELINE_URL: timeline,
        u.GLOBAL_URL: global_page,
    }

    def fetch(url):
        if pages[url] is None:
            raise FetchFailure("blocked", kind="blocked", status_code=403)
        return pages[url]

    return u.UCSFAdapter(minimum_expected_programmes=3).parse_catalog_from_fetcher(
        fetch
    )


def test_ucsf_reads_current_master_options_and_deduplicates_full_programme_names():
    rows = {p.id: p for p in _parse().programmes}
    assert len(rows) == 3
    ai = rows["ucsf-ai-and-computational-drug-discovery-and-development-ms"]
    assert ai.source_url.endswith("/programs/ai-comp-drug-discovery-development/")
    assert [(w.intake, w.opens_at, w.closes_at) for w in ai.windows] == [
        ("Summer 2027", "2026-09-01", "2026-12-01")
    ]
    glob = rows["ucsf-global-health-sciences-ms"]
    assert [(w.source_url, w.opens_at, w.closes_at) for w in glob.windows] == [
        (u.GLOBAL_URL, "2026-09-01", "2027-04-01")
    ]
    assert not rows["ucsf-global-health-sciences-ms-part-time"].windows


def test_ucsf_blocked_timeline_preserves_directory_and_independent_sources():
    cat = _parse(timeline=None)
    assert len(cat.programmes) == 3
    assert sum(len(p.windows) for p in cat.programmes) == 1
    assert cat.diagnostics["detailFailedProgrammeIds"] == [
        "ucsf-ai-and-computational-drug-discovery-and-development-ms"
    ]


@pytest.mark.parametrize(
    "invalid", ["Tuesday, September 1, 2025", "September", "Tuesday, September 1, 2027"]
)
def test_ucsf_incomplete_or_conflicting_dates_never_form_exact_windows(invalid):
    with pytest.raises(ValueError):
        _parse(timeline=TABLE.replace("Tuesday, September 1, 2026", invalid))


def test_ucsf_rejects_partial_and_offsite_directories():
    with pytest.raises(ValueError):
        _parse(
            index=INDEX.replace(
                'href="/programs/ai', 'href="https://example.org/programs/ai'
            )
        )
    with pytest.raises(ValueError):
        _parse(form=APPLY.replace("Master's", "Doctoral"))
    with pytest.raises(ValueError):
        _parse(timeline=TABLE.replace("Master’s Programs", "Doctoral Programs"))
    with pytest.raises(ValueError):
        _parse(global_page=GLOBAL.replace("April 1, 2027 Application deadline", ""))


def test_ucsf_clinical_uses_programme_deadlines_not_certificate_dates():
    html = """Clinical and Epidemiological Master's program
    October 1, 2026: Application period opens for the 2027-28 year
    February 1, 2027: Priority deadline <ul><li>Applications are reviewed first.</li></ul>
    March 30, 2027: Final Master's application deadline
    May 5, 2027: Final Certificate application deadline
    Mid-July 2027: Admitted students begin courses"""
    windows = u._clinical(html)
    assert [w.closes_at for w in windows] == ["2027-02-01", "2027-03-30"]
    assert all(
        w.intake == "Summer 2027" and w.opens_at == "2026-10-01" for w in windows
    )
    with pytest.raises(ValueError):
        u._clinical(html.replace("March 30", "January 12"))
    with pytest.raises(ValueError):
        u._clinical(html.replace("Final Master's", "Final Certificate"))


def test_ucsf_restricted_and_joint_routes_have_separate_evidence():
    directory = INDEX.replace(
        "</div>",
        """
    <a href="/programs/oral-craniofacial-sciences-ms/">Oral and Craniofacial Sciences (MS)</a>
    <a href="/programs/history-health-sciences-ma/">History of Health Sciences (MA)</a>
    <a href="/programs/translational-medicine-mtm/">Translational Medicine (MTM)</a>
    </div>""",
    )
    pages = {
        u.CATALOG_URL: directory,
        u.APPLICATION_URL: APPLY,
        u.TIMELINE_URL: TABLE,
        u.GLOBAL_URL: GLOBAL,
        u.CATALOG_URL
        + "oral-craniofacial-sciences-ms/": "Only students accepted and enrolled in a UCSF School of Dentistry residency program may apply.",
        u.CATALOG_URL
        + "history-health-sciences-ma/": "We are not accepting applications for the History of Health Sciences MA.",
        u.CATALOG_URL
        + "translational-medicine-mtm/": '<a href="https://mtm.berkeley.edu/admissions/">Apply now</a>',
    }
    rows = {
        p.name: p
        for p in u.UCSFAdapter(minimum_expected_programmes=6)
        .parse_catalog_from_fetcher(pages.__getitem__)
        .programmes
    }
    assert rows[u.ORAL].admission_route == "restricted-master"
    candidate = _candidate_record(u.UCSFAdapter(), rows[u.ORAL], None, "2026-12-17")
    Programme.model_validate(candidate["programme"])
    assert candidate["admissionRoute"] == "restricted-master"
    assert "dentistry residents" in candidate["evidenceExcerpt"]
    assert not rows[u.HISTORY].windows
    assert (
        rows["Translational Medicine, MTM"].application_url
        == "https://mtm.berkeley.edu/admissions/"
    )
    pages[u.CATALOG_URL + "translational-medicine-mtm/"] = (
        '<a href="https://example.org/">Apply now</a>'
    )
    with pytest.raises(ValueError):
        u.UCSFAdapter(minimum_expected_programmes=6).parse_catalog_from_fetcher(
            pages.__getitem__
        )
