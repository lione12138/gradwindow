from gradwindow.programme_adapters import bath


def test_placement_is_separate_and_failed_detail_cannot_inherit_sibling_dates():
    adapter = bath.BathAdapter()
    adapter.minimum_expected_programmes = 2
    index = f"""
    <a href="{URL}msc-drug-discovery">Drug Discovery MSc – 1 year</a>
    <a href="{URL}msc-drug-discovery-with-professional-placement">Drug Discovery MSc – 2 years with professional placement</a>
    """

    def fetch(url):
        if url.endswith("-with-professional-placement/"):
            raise ValueError("unavailable")
        return {
            URL: index,
            bath.TIMELINE_URL: TIMELINE,
            URL + "msc-drug-discovery/": DETAIL.replace(
                "Computer Science", "Drug Discovery"
            ),
        }[url]

    catalog = adapter.parse_catalog_from_fetcher(fetch)
    regular, placement = catalog.programmes
    assert regular.id == "bath-drug-discovery-msc-msc"
    assert len(regular.windows) == 2
    assert not placement.windows
    assert catalog.diagnostics["detailFailedProgrammeIds"] == [placement.id]


URL = "https://www.bath.ac.uk/courses/postgraduate-2027/taught-postgraduate-courses/"
TIMELINE = """<h1>September 2026</h1><h2>3 September</h2>
<h3>Online applications open for courses starting in 2027</h3>"""
INDEX = f"""
<a href="{URL}msc-computer-science">Computer Science MSc – 1 year</a>
<a href="{URL}msc-computer-science-online-minimum-2-years-3-months">Computer Science MSc – 2 years online</a>
<a href="{URL}msc-computer-science/">Computer Science MSc – 1 year</a>
<a href="{URL}pg-cert-business">Business PG Cert – 1 year</a>
<a href="{URL.replace("www.bath.ac.uk", "other.example")}msc-bad">Bad MSc</a>
"""
APPLY = "https://samis.bath.ac.uk/urd/sits.urd/run/siw_ipp_lgn.login?process=siw_ipp_app&code1=TDUCM-CS01&code2=0012"
DETAIL = f"""
<h1>Computer Science MSc</h1><p class="page-subheading">1 year, starting in September 2027</p>
<a href="{APPLY}">Apply to Bath</a>
<li class="row"><div>Home application deadline</div><div>31 August 2027<p>Apply early.</p></div></li>
<li class="row"><div>Overseas application deadline</div><div>31 July 2027<p>Apply early.</p></div></li>
"""


def discover(timeline=TIMELINE, detail=DETAIL):
    adapter = bath.BathAdapter()
    adapter.minimum_expected_programmes = 1
    pages = {
        URL: INDEX,
        bath.TIMELINE_URL: timeline,
        URL + "msc-computer-science/": detail,
    }
    return adapter.parse_catalog_from_fetcher(pages.__getitem__)


def test_bath_home_overseas_and_online_routes_are_distinct():
    result = discover()
    courses = {p.id: p for p in result.programmes}
    assert len(courses) == 2
    assert not courses["bath-computer-science-msc-msc"].windows
    campus = courses["bath-computer-science-msc"]
    assert campus.application_url == APPLY
    assert {(w.applicant_categories[0], w.closes_at) for w in campus.windows} == {
        ("domestic-students", "2027-08-31"),
        ("international-students", "2027-07-31"),
    }
    assert all(
        w.opens_at == "2026-09-03" and w.opens_at_basis == "official"
        for w in campus.windows
    )
    assert bath.TIMELINE_URL in campus.deadline_text


def test_bath_no_fallback_to_another_cycle_or_notes():
    result = discover(
        TIMELINE.replace("2027", "2026"), DETAIL.replace("31 July 2027", "July 2027")
    )
    windows = [w for p in result.programmes for w in p.windows]
    assert len(windows) == 1
    assert windows[0].opens_at is None and windows[0].opens_at_basis == "missing"
    assert not any(
        p.windows
        for p in discover(
            detail=DETAIL.replace("September 2027", "September 2026")
        ).programmes
    )
