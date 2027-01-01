"""Editorial guidance. Examples never supply tracker dates or eligibility flags."""

import html
from dataclasses import dataclass

from .guide_content import Comparison, Programme
from .programme_guides import COMPARISONS
from .subject_topics import SUBJECT_AREAS, TOPICS


@dataclass(frozen=True)
class Guide:
    slug: str
    title: str
    label: str
    description: str
    reviewed: str
    body: str


CHECKLIST = Guide(
    slug="masters-application-checklist",
    title="Master’s Application Checklist for Transcripts and References",
    label="Application checklist",
    description=(
        "Check when referees receive invitations, which transcript to upload and how to "
        "follow up on missing documents, with Stanford, Oxford and UBC examples."
    ),
    reviewed="2026-12-31",
    body="""<p>You have submitted the form. Two references have arrived and a third is
still pending. Can the university start assessing your application? At Oxford it can,
if the rest of your file is complete. At Stanford you should still plan for all three
to arrive by the deadline. At UBC, check how many your programme requests.</p>
<nav class="guide-nav" aria-label="Checklist sections">
  <a href="#checklist">Check my file</a>
  <a href="#stanford">Stanford</a>
  <a href="#oxford">Oxford</a>
  <a href="#ubc">UBC Vancouver</a>
  <a href="#missing">Missing documents</a>
</nav>
<section id="checklist" class="guide-checks">
  <h2>What still needs to arrive?</h2>
  <p>Use one checklist per programme and intake. Follow the instructions for
  your own course if they differ from the graduate school guidance below.</p>
  <label><input type="checkbox" autocomplete="off"><span>I recorded the form cutoff,
  time zone and any separate deadlines for references, fees and test results.</span></label>
  <label><input type="checkbox" autocomplete="off"><span>I confirmed who can write
  each reference, when the portal sends invitations and how each writer will submit.</span></label>
  <label><input type="checkbox" autocomplete="off"><span>I checked every transcript
  page for my name, institution, course titles and grades. I included the grading
  key and certified translation where required.</span></label>
  <label><input type="checkbox" autocomplete="off"><span>I matched the statement,
  CV and any writing sample or portfolio to this course’s prompts and file limits.</span></label>
  <label><input type="checkbox" autocomplete="off"><span>I saved the submission receipt
  and checked the portal for outstanding items, including anything sent by other people.</span></label>
  <p class="trust-note">These ticks are temporary. To keep a preparation list for a
  saved application, sign in and use the document checklist in
  <a href="../../#my-account">your account</a>.</p>
</section>
<section id="stanford">
  <h2>Stanford · Can I submit before all three letters arrive?</h2>
  <p>Yes, for programmes using Stanford Graduate Admissions. Enter your three
  recommenders early. Each receives a personal submission link when you register
  them. Unless your programme specifies another date, all three letters are due
  by the application deadline. A late upload may appear in your file without
  being reviewed.</p>
  <p>For the initial review, upload an unofficial transcript from each institution
  where you pursued an undergraduate or graduate degree, including any current
  programme. If records are unavailable in English, include the original and a
  complete, literal translation from your institution or a professional service.
  After accepting an offer, arrange the official records before enrolment.</p>
  <p class="guide-sources">
    <a href="https://gradadmissions.stanford.edu/apply/recommendations">Stanford recommendations</a>
    · <a href="https://gradadmissions.stanford.edu/apply/faq">Late letters</a>
    · <a href="https://gradadmissions.stanford.edu/apply/transcripts">Transcript rules</a>
  </p>
</section>
<section id="oxford">
  <h2>Oxford · What if I am still studying?</h2>
  <p>Request an official interim transcript with grades to date. If you cannot
  obtain a transcript document, check that a student portal screenshot shows
  your name, institution, course title and a breakdown of marks. For records
  in another language, include the original and an English translation that
  meets Oxford’s certification rules.</p>
  <p>Register three referees. Two references received by the deadline allow an
  otherwise complete application to proceed to assessment. Follow up on the third
  promptly because the department may need it before making a decision. If you apply
  to two courses, check receipt separately for each.</p>
  <p class="guide-sources">
    <a href="https://www.ox.ac.uk/admissions/graduate/application-guide/supporting-documents/official-transcript">Oxford transcripts and translations</a>
    · <a href="https://www.ox.ac.uk/admissions/graduate/application-guide/references/registering-referees">Referee requirements</a>
  </p>
</section>
<section id="ubc">
  <h2>UBC Vancouver · Why has my referee received no email?</h2>
  <p>UBC’s graduate application system sends the invitation when you submit the
  application. Agree on a submission day with your referees so they have time to
  respond. The programme sets the number of references, from two to four, and
  which can be professional or academic.</p>
  <p>Use an institutional address for the online route. If a referee only has
  a free email account, check UBC’s paper submission instructions early. After
  submission, open References in My Applications to check the address or resend
  an invitation.</p>
  <p class="guide-sources">
    <a href="https://www.grad.ubc.ca/prospective-students/application-admission/letters-reference">UBC reference types</a>
    · <a href="https://www.grad.ubc.ca/prospective-students/application-admission/application-frequently-asked-questions">Invitations and reminders</a>
  </p>
</section>
<section id="missing">
  <h2>A document was sent but still shows as missing</h2>
  <p>Compare the submission receipt with the programme, intake and application ID
  in the portal. Check the university’s processing guidance. If the cutoff is close,
  contact the admissions team through its published channel. You can adapt this note.</p>
  <blockquote>I applied for [programme and intake], application [ID]. My portal
  still lists [item] as outstanding. It was sent on [date and time zone] via
  [method]. Could you confirm whether it has been matched to my file and whether I
  need to take any action before the deadline?</blockquote>
  <p><a href="../masters-application-deadlines/">Check the wording of your deadline</a>
  · <a href="../../subjects/">Compare application rounds</a></p>
</section>""",
)


DATA_SCIENCE = Guide(
    slug="data-science-masters-prerequisites",
    title="Data Science Master’s Prerequisites at Helsinki, ETH Zurich and UCL",
    label="Data science prerequisites",
    description=(
        "Map your transcript to data science prerequisites at Helsinki, ETH Zurich and UCL. "
        "Compare credit rules, programming evidence and applicant categories for 2027 entry."
    ),
    reviewed="2026-12-31",
    body="""<p>Start with your transcript and the syllabus for each quantitative
course. Helsinki specifies minimum credits by subject. ETH Zurich describes the
content of a comparable degree. UCL asks for a quantitative background and
programming experience. These examples cover the named programmes for 2027 entry.</p>
<nav class="guide-nav" aria-label="Data science examples">
  <a href="#helsinki">Helsinki</a>
  <a href="#eth">ETH Zurich</a>
  <a href="#ucl">UCL</a>
  <a href="#worksheet">Coursework worksheet</a>
</nav>
<section id="helsinki">
  <h2>Helsinki · Will a course still in progress count?</h2>
  <p>For the Master’s Programme in Data Science, count only studies completed
  by the application deadline. Check each minimum separately.</p>
  <ul class="study-requirements">
    <li><strong>15 credits</strong> in programming, algorithms and data structures combined</li>
    <li><strong>5 credits</strong> in probability and statistics combined</li>
    <li><strong>10 credits</strong> in mathematics, including subjects such as linear algebra or calculus</li>
  </ul>
  <p>Suppose your accepted credits total 30, split 18, 4 and 8 in the order
  above. You would still be short by one credit in probability and statistics
  and two in mathematics. Keep courses finishing after the cutoff separate.
  The university assesses how your studies fit these groups.</p>
  <p>Complete the motivation letter in the application form. Link a previous
  course or project to a specific part of the programme you want to study.</p>
  <p class="guide-sources">
    <a href="https://www.helsinki.fi/en/degree-programmes/data-science-masters-programme">Helsinki programme</a>
    · <a href="https://opintopolku.fi/konfo/en/hakukohde/1.2.246.562.20.00000000000000094027/valintaperuste">2027 admission criteria on Studyinfo</a>
  </p>
</section>
<section id="eth">
  <h2>ETH Zurich · Which application window fits my degree?</h2>
  <p>Use the country of your bachelor’s institution when choosing a window.
  The later window is reserved for Swiss bachelor’s degrees. Even a subsequent
  Swiss master’s degree does not move an international bachelor’s degree into
  that window.</p>
  <p>For the Data Science MSc, compare your coursework with the 76 ECTS
  requirements profile. It covers 30 ECTS in mathematics, 30 in computer science
  and 16 in data analysis and data management. Check the topics within each
  group, including numerical methods and complexity theory. A matching credit
  total alone cannot establish eligibility.</p>
  <p>For the international bachelor’s route, prepare two letters in English.
  ETH prefers academic referees. The motivation letter should take about one
  A4 page in English. Check the materials tab for your own degree type.</p>
  <p class="guide-sources">
    <a href="https://ethz.ch/en/studies/master/application/dates.html">ETH application windows</a>
    · <a href="https://ethz.ch/content/dam/ethz/common/docs/master-profile/englisch/ingenieurwissenschaften/MSc-DataScience-Appendix.pdf#page=3">Requirements profile (PDF, page 3)</a>
    · <a href="https://ethz.ch/en/studies/master/application/master-datascience.html">Documents by degree type</a>
  </p>
</section>
<section id="ucl">
  <h2>UCL · How can I show programming experience?</h2>
  <p>UCL’s Data Science MSc requires at least a UK upper second-class degree
  in a quantitative discipline or an international equivalent. Check the
  country equivalency on the course page. Identify where you studied mathematical
  methods and linear algebra, then locate evidence of introductory probability
  and statistics.</p>
  <p>Prior experience in a high-level programming language is required. Choose
  one assignment you can explain. Name the language, describe what you implemented
  and say how you checked the result. If it was a group project, specify your part.</p>
  <p>Before recording the deadline, check the row that matches whether you
  need a visa. UCL lists separate dates for these groups.</p>
  <p class="guide-sources"><a href="https://www.ucl.ac.uk/study/prospective-students/graduate/courses/data-science-msc">UCL entry requirements and application dates</a></p>
</section>
<section id="worksheet">
  <h2>Build a coursework worksheet</h2>
  <p>Make a working copy for each programme. Use the credit units printed on
  your transcript unless the university gives conversion instructions. The
  worksheet is for your own planning. Upload only what the course requests.</p>
  <ol>
    <li>Copy each module’s code, exact title, credits and completion date.</li>
    <li>Match it to a requirement. Record the syllabus page that shows the relevant topics.</li>
    <li>Flag overlaps. If a module covers probability and programming, ask how to
    allocate its credits before counting it twice.</li>
  </ol>
  <p><a href="../../subjects/data-science/">Compare verified data science rounds</a>
  · <a href="../masters-application-checklist/">Prepare transcripts and references</a></p>
</section>""",
)


def comparison_guide(item: Comparison) -> Guide:
    """Only link to live dates on the tracker. Examples describe admissions rules."""
    jump = []
    sections = []
    for course in item.programmes:
        name = html.escape(course.name)
        anchor = html.escape(course.anchor, quote=True)
        jump.append(
            f'<a href="#{anchor}"><strong>{name}</strong>'
            f"<span>{html.escape(course.distinction)}</span></a>"
        )
        sources = " · ".join(
            f'<a href="{html.escape(url, quote=True)}">{html.escape(label)}</a>'
            for label, url in course.sources
        )
        school = html.escape(course.university, quote=True)
        sections.append(
            f'<section id="{anchor}" class="guide-programme"><h2>{name}</h2>'
            f"<p>{html.escape(course.rule)}</p><p>{html.escape(course.action)}</p>"
            f'<p class="guide-sources">{sources} · '
            f'<a href="../../university/{school}/">School deadlines</a></p></section>'
        )
    subjects = " · ".join(
        f'<a href="../../subjects/{slug}/">{html.escape(TOPICS[slug])}</a>'
        for slug in item.subjects
    )
    question = html.escape(item.question)
    body = (
        f"<p>{html.escape(item.introduction)}</p>"
        f'<p>Worked example · <a href="#example">{question}</a></p>'
        '<nav class="guide-options" aria-label="Compare programmes">'
        + "".join(jump)
        + "</nav>"
        + "".join(sections)
        + f'<section class="guide-example" id="example"><h2>{question}</h2>'
        f"<p>{html.escape(item.example)}</p><p>{html.escape(item.takeaway)}</p></section>"
        "<section><h2>Check dates and prepare your file</h2>"
        f"<p>Browse deadlines by subject · {subjects}</p>"
        "<p>The tracker lists verified rounds for matching programme titles. "
        "For other titles or intakes, use the university sources above.</p>"
        f'<p><a href="../{CHECKLIST.slug}/">Prepare transcripts and references</a>'
        ' · <a href="../">All application guides</a></p></section>'
    )
    return Guide(
        item.slug, item.title, item.label, item.description, item.reviewed, body
    )


def guide_directory() -> str:
    def entry(slug: str, name: str, detail: str, schools: str = "") -> str:
        byline = f"<small>{html.escape(schools)}</small>" if schools else ""
        return (
            f'<li><a href="./{slug}/">{html.escape(name)}</a>'
            f"<p>{html.escape(detail)}</p>{byline}</li>"
        )

    basics = entry(
        "masters-application-deadlines",
        "Which round can I use?",
        "Read opening dates, applicant groups, estimates and local cutoff times.",
    ) + entry(
        CHECKLIST.slug,
        "Has my complete application arrived?",
        "Check references and transcripts at Stanford, Oxford and UBC Vancouver.",
    )
    # A guide can cover several subject pages. List it under its primary subject.
    subjects = {}
    for item in COMPARISONS:
        schools = dict.fromkeys(course.school_label for course in item.programmes)
        subjects[item.subjects[0]] = entry(
            item.slug, item.label, item.question, " · ".join(schools)
        )
    subjects["data-science"] = entry(
        DATA_SCIENCE.slug,
        "Data science",
        "How do I check course credits and programming experience?",
        "Helsinki · ETH Zurich · UCL",
    )
    sections = []
    jumps = []
    for area, (heading, topics) in SUBJECT_AREAS.items():
        entries = "".join(subjects[s] for s in topics if s in subjects)
        if not entries:
            continue
        label = html.escape(heading)
        jumps.append(f'<a href="#area-{area}">{label}</a>')
        sections.append(
            f'<section id="area-{area}"><h2>{label}</h2>'
            f'<ul class="guide-list">{entries}</ul></section>'
        )
    return (
        "<p>Compare entry requirements using your degree, transcript and work history. "
        "Each guide includes a worked example and links to the universities’ own rules.</p>"
        '<nav class="subject-areas" aria-label="Browse guides">'
        + "".join(jumps)
        + '<a href="#submission">Before submitting</a></nav>'
        + "".join(sections)
        + '<section id="submission"><h2>Before submitting</h2>'
        f'<ul class="guide-list">{basics}</ul></section>'
        '<p><a href="../subjects/">Compare verified deadlines by subject</a>'
        ' · <a href="../sources.html">Find a university or country</a></p>'
    )


def _requirements_link(item: Comparison, course: Programme) -> str:
    title = html.escape(course.degree_label)
    return (
        f'<a href="../../guides/{item.slug}/#{course.anchor}">{title} requirements</a>'
    )


# Similar titles can have different rules, including different degrees at one school.
PROGRAMME_GUIDE_LINKS = {
    (course.university, course.tracker_id): _requirements_link(item, course)
    for item in COMPARISONS
    for course in item.programmes
    if course.tracker_id
}


def school_guide_link(school: str) -> str:
    anchors = {
        "stanford-university": (CHECKLIST, "stanford"),
        "university-of-oxford": (CHECKLIST, "oxford"),
        "university-of-british-columbia": (CHECKLIST, "ubc"),
        "eth-zurich-swiss-federal-institute-of-technology": (DATA_SCIENCE, "eth"),
        "ucl-university-college-london": (DATA_SCIENCE, "ucl"),
        "university-of-helsinki": (DATA_SCIENCE, "helsinki"),
    }
    links = []
    if school in anchors:
        guide, fragment = anchors[school]
        label = {
            "stanford": "When Stanford needs your letters and transcripts",
            "oxford": "Oxford references and interim transcripts",
            "ubc": "When UBC Vancouver contacts your referees",
        }.get(fragment, "Data Science MSc prerequisites for 2027 entry")
        links.append(f'<a href="../../guides/{guide.slug}/#{fragment}">{label}</a>')
    for item in COMPARISONS:
        for course in item.programmes:
            if course.university == school:
                links.append(_requirements_link(item, course))
    return '<p class="school-guides">' + " · ".join(links) + "</p>" if links else ""
