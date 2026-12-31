from __future__ import annotations

from gradwindow.content import (
    deadline_signal_text,
    evidence_context,
    evidence_excerpt,
    evidence_matches_target_dates,
    extract_main_text,
)
from gradwindow.http_client import DEFAULT_USER_AGENT, FetchedPage, FetchFailure
from gradwindow.monitor import (
    check_university,
    content_fingerprint,
    evaluate_content_change,
    extract_fetched_text,
    previous_success_fields,
    summarize_monitor_results,
)
from gradwindow.schedule_dates import schedule_dates_match


def test_changing_hidden_validation_label_does_not_mask_admissions_changes():
    html = (
        "<main>Fall 2027<form>Apply by April 5, 2027"
        '<div class="gfield--type-honeypot gform_validation_container">'
        "<label>Phone</label><input><span>This field is for validation purposes "
        "and should be left unchanged.</span></div></form></main>"
    )
    expected = content_fingerprint(html)
    assert content_fingerprint(html.replace("Phone", "Company")) == expected
    assert content_fingerprint(html.replace("Phone", "URL")) == expected
    assert content_fingerprint(html.replace("April 5", "April 6")) != expected
    assert "April 6" in extract_main_text(html.replace("Phone", "April 6"))
    assert "Phone" in extract_main_text(html.replace("gform_validation_container", ""))
    assert "Phone" in extract_main_text(html.replace("gfield--type-honeypot", ""))
    assert "Phone" in extract_main_text(html.replace("unchanged.", "unchanged. Apply!"))


def test_uva_international_panel_tracks_dates_and_exceptions_only():
    import json

    def page(
        rows,
        title="Application and admission - Master's Logic - University of Amsterdam",
    ):
        return (
            f"<title>{title}</title><main>1. Check the deadlines</main>"
            '<script id="__NUXT_DATA__" type="application/json">'
            f"{json.dumps(rows)}</script>"
        )

    route = "/en/masters/masters-programmes/logic/application-and-admission/international-prior-education-foldout-menu"
    rows = [
        route,
        "Applying is possible from 1 October on.",
        {"token": 57},
        "EU/EEA students:",
        "15 March 23.59 CET",
        "Non-EU/EEA students:",
        "15 January 23.59 CET",
        "Dutch students use the EU/EEA deadline.",
        "Deadline with a UvA Scholarship",
        "1 December 2026",
    ]
    before = page(rows)
    assert "1 October" in extract_main_text(before)
    assert "1 December" not in extract_main_text(before)
    for field in ("1 October", "15 March", "15 January", "Dutch students"):
        assert content_fingerprint(before) != content_fingerprint(
            before.replace(field, "changed")
        )
    assert content_fingerprint(before) == content_fingerprint(
        before.replace("57", "99")
    )
    for invalid in (
        page(rows + rows),
        page(rows[1:]),
        page(rows[:-2]),
        page(rows, "Other university"),
        before.replace("[", "{", 1),
        before.replace("Non-EU/EEA students", "unknown"),
    ):
        assert extract_main_text(invalid) == "1. Check the deadlines"


def test_academic_catalogue_keeps_only_linked_overview_and_admission_tabs():
    html = """
    <title>MSc | Johns Hopkins University Academic Catalogue</title>
    <header id="header"><div class="page-title"><h1>Statistics MSc</h1></div></header>
    <main id="contentarea">Edition
      <nav><a role="tab" aria-controls="textcontainer">Overview</a>
      <a role="tab" aria-controls="admissiontextcontainer">Admission</a></nav>
      <div role="tabpanel" id="textcontainer" aria-labelledby="texttab" aria-hidden="true">Full time</div>
      <div role="tabpanel" id="admissiontextcontainer" aria-labelledby="admissiontexttab"
          aria-hidden="true">Apply in April<span aria-hidden="true">obsolete</span></div>
      <div role="tabpanel" id="other" aria-hidden="true">Other dates</div>
    </main>"""
    text = extract_main_text(html)
    assert "Statistics MSc" in text and "Full time" in text and "Apply in April" in text
    assert "obsolete" not in text and "Other dates" not in text
    assert content_fingerprint(html) != content_fingerprint(
        html.replace("April", "May")
    )
    assert "Apply in April" not in extract_main_text(
        html.replace("Johns Hopkins", "Other")
    )
    assert "Apply in April" not in extract_main_text(
        html.replace('aria-controls="admissiontextcontainer"', "")
    )


def test_fingerprint_ignores_scripts_comments_and_whitespace() -> None:
    first = """
    <html><body><h1>Graduate Admissions</h1>
    <script>window.timestamp = 1</script><!-- generated -->
    <p>Applications open.</p></body></html>
    """
    second = """
    <html>
      <body><h1>Graduate Admissions</h1>
      <script>window.timestamp = 999</script>
      <p>Applications   open.</p></body>
    </html>
    """
    assert content_fingerprint(first) == content_fingerprint(second)


def test_fingerprint_changes_when_visible_content_changes() -> None:
    assert content_fingerprint("<p>Open</p>") != content_fingerprint("<p>Closed</p>")


def test_course_deadline_before_article_is_monitored_with_its_entry_year():
    banner = (
        '<section class="course__hero"><h1>MSc <small>2027 entry</small></h1>'
        '<p>Marketing</p><p class="application-deadline">5 August 2027</p></section>'
    )
    article = "<article>Admission requirements</article>"
    page = banner + article
    assert content_fingerprint(page) != content_fingerprint(
        page.replace("5 August", "6 August")
    )
    assert content_fingerprint(page) != content_fingerprint(
        page.replace("2027 entry", "2028 entry")
    )
    assert content_fingerprint(page) == content_fingerprint(
        page.replace("Marketing", "Updated")
    )
    assert content_fingerprint(banner + page) == content_fingerprint(article)
    assert content_fingerprint(page + article) == content_fingerprint(article)
    assert content_fingerprint(
        page.replace("course__hero", "sidebar")
    ) == content_fingerprint(article)


def test_rice_program_monitor_includes_the_term_data_instead_of_the_spinner():
    page = (
        '<div id="rgps-dl" data-key="P101644" '
        'data-terms="Fall 2027~101~2026-09-01~2027-02-15~2027-05-01~2027-07-01'
        '|Spring 2027~92~2026-08-01">Loading deadlines…</div>'
    )
    assert "P101644" in extract_main_text(page)
    assert "Spring 2027~92~2026-08-01" in extract_main_text(page)
    assert evidence_matches_target_dates(
        evidence_excerpt(page), ["2026-09-01", "2027-05-01"]
    )
    assert content_fingerprint(page) != content_fingerprint(
        page.replace("2027-05-01", "2027-05-02")
    )
    assert content_fingerprint(page) != content_fingerprint(
        page.replace("P101644", "P101600")
    )
    assert "2027-05-01" not in extract_main_text(page.replace("rgps-dl", "other"))


def test_reviewed_spanish_dates_and_weekday_qualified_dates():
    text = "Postulaciones Del 3 de Agosto 2026 al 1 de Marzo 2027."
    assert schedule_dates_match(text, ["2026-08-03", "2027-03-01"])
    assert not schedule_dates_match(text, ["2026-08-13", "2027-03-01"])
    assert not schedule_dates_match(text, ["2027-08-03", "2028-03-01"])
    dates = ["2027-04-05", "2027-04-16"]
    period = "April 5(Mon) ~ April 16 (Fri), 2027."
    assert schedule_dates_match(period, dates)
    assert not schedule_dates_match(period.replace("Mon", "Wed"), dates)
    assert not schedule_dates_match(period.replace("2027", "2028"), dates)


def test_reviewed_swedish_dates_require_exact_year_and_month():
    period = ["2027-03-15", "2027-04-15"]
    text = "Anmälan öppnar 15 mars 2027. Sista anmälningsdag 15 april 2027."
    assert schedule_dates_match(text, period)
    assert not schedule_dates_match(text.replace("15 mars", "5 mars"), period)
    assert not schedule_dates_match(text.replace("mars 2027", "mars"), period)
    assert not schedule_dates_match(text.replace("april", "maj"), period)


def test_reviewed_danish_dates_keep_both_years_and_the_day_separator():
    period = ["2026-11-05", "2027-03-01"]
    text = "5. november 2026 … 1. marts 2027"
    assert schedule_dates_match(text, period)
    assert not schedule_dates_match(text.replace("5.", "15."), period)
    assert not schedule_dates_match(text.replace("2026", ""), period)
    assert not schedule_dates_match(text.replace("1. marts", "1. maj"), period)


def test_reviewed_dutch_dates_require_both_days_and_years():
    period = ["2026-10-01", "2027-01-15"]
    text = "Vanaf 1 oktober 2026. Ingediend voor 15 januari 2027 24.00 uur."
    assert schedule_dates_match(text, period)
    for token in ("2026", "2027", "1 oktober", "januari"):
        assert not schedule_dates_match(text.replace(token, ""), period)
    assert not schedule_dates_match(text.replace("15 januari", "5 januari"), period)
    assert not schedule_dates_match(text.replace("1 oktober", "11 oktober"), period)


def test_fingerprint_keeps_page_body_when_breadcrumbs_are_disabled():
    page = (
        '<body class="no-breadcrumbs"><div class="breadcrumb">Home</div>'
        "<main><p>Applications open September 15, 2026.</p></main></body>"
    )
    assert content_fingerprint(page) == content_fingerprint(page.replace("Home", "A"))
    assert content_fingerprint(page) != content_fingerprint(page.replace("15", "18"))


def test_fingerprint_uses_visible_guidance_when_primary_container_is_empty():
    guidance = "<p>Apply by 15 January 2027</p>"
    for placeholder in ("<main></main>", "<article>   </article>"):
        assert content_fingerprint(
            f"<body>{placeholder}{guidance}</body>"
        ) == content_fingerprint(guidance)
    page = f'<body>Other text<section role="main">{guidance}<article/></section></body>'
    assert content_fingerprint(page) == content_fingerprint(guidance)
    blank = "<body><main></main><script>fake date</script><nav>Menu</nav></body>"
    assert content_fingerprint(blank) == content_fingerprint("")
    hidden = '<main aria-hidden="true">Applications open on 1 April 2027.</main>'
    assert content_fingerprint(hidden + guidance) == content_fingerprint(guidance)


def test_fingerprint_ignores_navigation_and_cookie_banners() -> None:
    first = """
    <body><nav>Menu A</nav><main><p>Applications open.</p></main>
    <div class="cookie-banner">Accept cookies</div></body>
    """
    second = """
    <body><nav>Menu B</nav><main><p>Applications open.</p></main>
    <div class="cookie-banner">Different cookies</div></body>
    """
    assert content_fingerprint(first) == content_fingerprint(second)


def test_evidence_excerpt_prioritizes_deadline_content() -> None:
    html = """
    <body><nav>How to apply</nav><main>
    <p>General course description with application examples.</p>
    <p>The application deadline is 15 January 2027.</p>
    <p>Applications may close early.</p>
    </main></body>
    """
    excerpt = evidence_excerpt(html, ["2027-01-15"])
    assert "15 January 2027" in excerpt
    assert "How to apply" not in excerpt
    context = evidence_context(html, ["2027-01-15"])
    assert context["contentSelector"] == "main"
    assert context["matchedText"] == "The application deadline is 15 January 2027."
    assert context["matchedTextBefore"] == (
        "General course description with application examples."
    )


def test_evidence_matching_supports_chinese_dates() -> None:
    excerpt = "申请时间：2025年10月20日至2025年12月23日。"
    assert evidence_matches_target_dates(
        excerpt,
        ["2025-10-20", "2025-12-23"],
    )


def test_evidence_matching_supports_english_ordinal_dates() -> None:
    excerpt = "Applications run from September 3, 2025 until December 23rd, 2025."
    assert evidence_matches_target_dates(
        excerpt,
        ["2025-09-03", "2025-12-23"],
    )


def test_evidence_cannot_assemble_dates_across_rounds_or_years():
    text = (
        "September 15, 2026. Deadline: January 7, 2027. Interviews: 15 February 2027."
    )
    assert evidence_matches_target_dates(
        text, ["2026-09-15", "2027-01-07", "2027-02-15"]
    )
    for missing in ["2027-09-15", "2027-01-15", "2026-01-07"]:
        assert not evidence_matches_target_dates(text, [missing])
    assert not evidence_matches_target_dates(
        "2027 intake | September 15 | January 7", ["2027-01-07"]
    )
    assert evidence_matches_target_dates(
        "7th Jan. 2027 / Sept. 5th, 2026", ["2027-01-07", "2026-09-05"]
    )


def test_yearless_application_table_preserves_row_and_column_order():
    html = """<main><table><tr><th>Intake</th><th>Applications Open</th>
    <th>Application Deadline - International</th><th>Application Deadline - Domestic</th></tr>
    <tr><td>FALL</td><td>September 15</td><td>January 7</td><td>January 8</td></tr>
    </table><table><tr><th>Social calendar</th></tr><tr><td>June 5</td></tr></table></main>"""
    signal = deadline_signal_text(html)
    assert "FALL | September 15 | January 7 | January 8" in signal
    assert signal != deadline_signal_text(html.replace("January 7", "January 9"))
    assert signal != deadline_signal_text(html.replace("FALL", "WINTER"))
    assert "June 5" not in signal
    assert not evidence_matches_target_dates(signal, ["2027-01-07"])


def test_confirmed_change_compares_with_last_confirmed_calendar(monkeypatch):
    class Page:
        body = "<main>Application deadline: January 7, 2027</main>"
        final_url = "https://example.edu"
        status_code = 200
        content_type = "text/html"
        bytes_read = 100
        truncated = False

    monkeypatch.setattr("gradwindow.monitor.fetch_page", lambda *a, **kw: Page())
    school = {"homepageUrl": Page.final_url}
    initial = check_university(school, None)
    Page.body = Page.body.replace("January 7", "January 8")
    pending = check_university(school, initial)
    assert pending["changed"] is False
    confirmed = check_university(school, pending)
    assert confirmed["changeSeverity"] == "deadline"
    assert confirmed["deadlineSignalHash"] != initial["deadlineSignalHash"]
    Page.body = Page.body.replace("</main>", "<p>News</p></main>")
    second = check_university(school, check_university(school, confirmed))
    assert second["changeSeverity"] == "application"


def test_tudelft_monitor_uses_public_masters_html_only_on_official_routes(monkeypatch):
    calls = []
    root = "https://www.tudelft.nl/en/education/"
    url = (
        root
        + "programmes/masters/gm/msc-geomatics/admission-and-application/non-dutch-bsc-degree"
    )
    html = "<main>Deadline is 1 April 2027 (23:59 CEST).</main>"

    def fetch(address, **options):
        calls.append(options)
        return FetchedPage(
            html, html.encode(), address, 200, "text/html", "utf-8", len(html), False
        )

    monkeypatch.setattr("gradwindow.monitor.fetch_page", fetch)
    for address in (
        url,
        root + "admission-and-application/msc-international-diploma/dates-deadlines",
    ):
        result = check_university(
            {"homepageUrl": address, "evidenceDates": ["2027-04-01"]}, None, True
        )
        assert result["status"] == "ok"
        assert result["bytesRead"] == len(html) and not result["truncated"]
        assert "1 April 2027" in result["evidenceContext"]["excerpt"]
        assert calls[-1]["user_agent"].startswith("GradWindow/")
        assert calls[-1]["accept"] == "text/html,application/xhtml+xml"
    for address in (
        url.replace("tudelft.nl", "tudelft.nl.example.org"),
        url.replace("tudelft.nl", "tudelft.nl@example.org"),
        url.replace("https:", "http:"),
        root + "programmes/bachelors",
        url + ".pdf",
    ):
        check_university({"homepageUrl": address}, None)
        assert calls[-1]["user_agent"] == DEFAULT_USER_AGENT


def test_tudelft_monitor_rejects_unusable_html_and_preserves_baseline(monkeypatch):
    url = "https://www.tudelft.nl/en/education/programmes/masters"
    school = {"homepageUrl": url}
    page = FetchedPage("partial", b"partial", url, 200, "text/html", "utf-8", 7, True)
    monkeypatch.setattr("gradwindow.monitor.fetch_page", lambda *a, **kw: page)
    previous = {"contentHash": "known"}
    for target, truncated in ((url, True), ("https://example.org", False)):
        page.final_url = target
        page.truncated = truncated
        result = check_university(school, previous, True)
        assert result["status"] == "blocked" and not result["changed"]
        assert result["contentHash"] == "known" and "evidenceContext" not in result

    page.final_url = url
    for media, body in (("application/json", "{}"), ("text/html", " ")):
        page.content_type, page.body = media, body
        result = check_university(school, previous, True)
        assert result["status"] == "blocked" and result["httpStatus"] == 200
        assert result["contentHash"] == "known" and "evidenceContext" not in result

    def blocked(*args, **kwargs):
        raise FetchFailure("Permission denied", kind="blocked", status_code=403)

    monkeypatch.setattr("gradwindow.monitor.fetch_page", blocked)
    result = check_university(school, previous, True)
    assert result["status"] == "blocked" and result["httpStatus"] == 403
    assert result["contentHash"] == "known" and "evidenceContext" not in result


def test_monitor_summary() -> None:
    summary = summarize_monitor_results(
        {
            "a": {"status": "ok", "changed": True},
            "b": {"status": "blocked", "changed": False},
            "c": {"status": "http-error", "changed": False},
        }
    )
    assert summary == {
        "total": 3,
        "ok": 1,
        "changed": 1,
        "blocked": 1,
        "errors": 1,
    }


def test_transient_errors_can_preserve_last_successful_baseline() -> None:
    previous = {
        "contentHash": "abc",
        "lastSuccessfulAt": "2026-06-13T10:00:00Z",
        "status": "ok",
    }
    assert previous_success_fields(previous) == {
        "contentHash": "abc",
        "lastSuccessfulAt": "2026-06-13T10:00:00Z",
    }


def test_change_requires_two_consecutive_identical_fingerprints() -> None:
    first = evaluate_content_change({"contentHash": "old"}, "new")
    assert first == {
        "contentHash": "old",
        "changed": False,
        "changeDetected": True,
        "pendingContentHash": "new",
        "pendingChangeCount": 1,
    }

    second = evaluate_content_change(
        {
            "contentHash": "old",
            "pendingContentHash": "new",
            "pendingChangeCount": 1,
        },
        "new",
    )
    assert second == {
        "contentHash": "new",
        "changed": True,
        "changeDetected": True,
        "pendingContentHash": None,
        "pendingChangeCount": 0,
    }


def test_a_different_second_fingerprint_restarts_confirmation() -> None:
    result = evaluate_content_change(
        {
            "contentHash": "old",
            "pendingContentHash": "candidate-a",
            "pendingChangeCount": 1,
        },
        "candidate-b",
    )
    assert result["changed"] is False
    assert result["pendingContentHash"] == "candidate-b"
    assert result["pendingChangeCount"] == 1


def test_fingerprint_version_change_rebuilds_the_baseline() -> None:
    result = evaluate_content_change(
        {
            "contentHash": "old",
            "fingerprintVersion": 1,
            "pendingContentHash": "new",
            "pendingChangeCount": 1,
        },
        "new",
        fingerprint_version=2,
    )
    assert result == {
        "contentHash": "new",
        "changed": False,
        "changeDetected": False,
        "pendingContentHash": None,
        "pendingChangeCount": 0,
        "fingerprintVersion": 2,
    }


def test_image_only_brochure_is_bound_to_reviewed_bytes(monkeypatch):
    import hashlib

    from gradwindow.programme_adapters import uestc

    url = uestc.GUIDE_URL
    page = FetchedPage("", b"%PDF test", url, 200, "application/pdf", "utf-8", 9, False)
    monkeypatch.setattr("gradwindow.monitor.fetch_page", lambda *args, **kwargs: page)
    digest = hashlib.sha256(page.raw_bytes).hexdigest()
    monkeypatch.setattr(uestc, "EXPECTED_GUIDE_SHA256", digest)
    school = {"homepageUrl": url, "evidenceDates": ["2026-12-01", "2027-03-01"]}
    result = check_university(school, None, True)
    assert result["status"] == "ok" and result["documentHash"] == digest
    assert "March 1st, 2027" in result["evidenceContext"]["excerpt"]
    page.raw_bytes = b"%PDF revised"
    next_result = check_university(school, result, True)
    assert next_result["status"] == "error" and "evidenceContext" not in next_result


def test_monitor_requires_complete_readable_source_and_keeps_last_success(monkeypatch):
    calls = []
    url = "https://example.edu/guide.PDF?year=2027"
    page = FetchedPage(
        "partial", b"%PDF", url, 200, "application/pdf", "utf-8", 4, True
    )

    def fetch(address, **kwargs):
        calls.append(kwargs)
        return page

    monkeypatch.setattr("gradwindow.monitor.fetch_page", fetch)
    for link in (url, "https://example.edu/?act=procFileDownload&file_srl=10"):
        result = check_university({"homepageUrl": link}, {"contentHash": "known"}, True)
        assert result["status"] == "error" and not result["changed"]
        assert result["contentHash"] == "known" and "evidenceContext" not in result
        assert 12_006_784 < calls[-1]["max_bytes"] <= 16_777_216
    for markup in (
        "<html><script>location.href='/verify'</script></html>",
        "<main> </main>",
    ):
        page.content_type = "text/html"
        page.truncated = False
        page.body = markup
        result = check_university(
            {"homepageUrl": "https://example.edu/html"}, {"contentHash": "known"}, True
        )
        assert result["status"] != "ok" and result["contentHash"] == "known"
        assert "evidenceContext" not in result and "max_bytes" not in calls[-1]


def test_reviewed_archive_tracks_only_one_complete_official_pdf(monkeypatch):
    from io import BytesIO
    from zipfile import ZipFile

    from gradwindow import monitor

    url = "https://www.law.nagoya-u.ac.jp/_userdata/Oct_General_LLM.zip"
    member = "Oct_General_LLM/PDF/Application Instruction and Forms_LL.M.general.Oct.2027.pdf"

    def archive(name, content):
        buf = BytesIO()
        with ZipFile(buf, "w") as out:
            out.writestr("ReadMe.pdf", b"%PDF other")
            out.writestr(name, content)
        return buf.getvalue()

    class Page:
        def extract_text(self):
            return "Applications accepted April 2, 2027 through April 8, 2027."

    class Reader:
        def __init__(self, stream):
            assert stream.read() == b"%PDF verified"
            self.pages = [Page()]

    raw = archive(member, b"%PDF verified")
    page = FetchedPage("", raw, url, 200, "application/zip", "", len(raw), False)

    def fetch(link, **kwargs):
        assert link == url and kwargs["max_bytes"] == monitor.MAX_DOCUMENT_BYTES
        return page

    monkeypatch.setattr(monitor, "fetch_page", fetch)
    monkeypatch.setattr(monitor, "PdfReader", Reader)
    result = check_university({"homepageUrl": url}, None, True)
    assert result["status"] == "ok"
    assert "April 8, 2027" in result["evidenceContext"]["excerpt"]
    assert result["contentHash"] == content_fingerprint(Page().extract_text())
    for data, final, truncated in [
        (raw, url, True),
        (raw, url + "?redirected", False),
        (archive("other.pdf", b"%PDF wrong"), url, False),
        (archive(member, b"not a PDF"), url, False),
        (b"not an archive", url, False),
    ]:
        page.raw_bytes, page.final_url, page.truncated = data, final, truncated
        failed = check_university({"homepageUrl": url}, result, True)
        assert failed["status"] == "error"
        assert failed["contentHash"] == result["contentHash"]
        assert "evidenceContext" not in failed


def test_non_pdf_fetched_text_uses_decoded_body() -> None:
    page = FetchedPage(
        body="<main>Applications open.</main>",
        raw_bytes=b"<main>Applications open.</main>",
        final_url="https://example.edu",
        status_code=200,
        content_type="text/html",
        charset="utf-8",
        bytes_read=31,
        truncated=False,
    )
    assert extract_fetched_text(page) == "<main>Applications open.</main>"


def test_pdf_fetched_text_uses_pdf_reader(monkeypatch) -> None:
    class FakePdfPage:
        def extract_text(self):
            return "申请时间：2025年10月20日至2025年12月23日"

    class FakePdfReader:
        def __init__(self, stream):
            assert stream.read() == b"%PDF fixture"
            self.pages = [FakePdfPage()]

    monkeypatch.setattr("gradwindow.monitor.PdfReader", FakePdfReader)
    page = FetchedPage(
        body="%PDF decoded incorrectly",
        raw_bytes=b"%PDF fixture",
        final_url="https://example.edu/notice.pdf",
        status_code=200,
        content_type="application/pdf",
        charset="utf-8",
        bytes_read=12,
        truncated=False,
    )
    assert "2025年10月20日" in extract_fetched_text(page)
