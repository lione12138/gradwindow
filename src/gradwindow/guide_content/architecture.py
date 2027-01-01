"""Architecture entry requirements and worked application example."""

from . import Comparison, Programme

ARCHITECTURE = Comparison(
    slug="architecture-masters-portfolio-and-degree-routes",
    label="Architecture",
    title="Architecture Master’s Applications and Portfolio Requirements",
    description=(
        "Compare UC Berkeley’s MArch and research MS with UBC and Lund. Check which "
        "degrees accept a different major and how to adapt a portfolio for each "
        "university."
    ),
    reviewed="2027-01-01",
    subjects=("architecture",),
    introduction=(
        "Start with the work you want to do. A furniture prototype can help you "
        "explain your design process to an MArch committee. A research proposal "
        "about how people use that furniture needs a different kind of evidence. "
        "Even at one university, the two routes ask for different files."
    ),
    programmes=(
        Programme(
            university="university-of-california-berkeley-ucb",
            anchor="berkeley-march",
            tracker_id="berkeley-20342-architecture-march",
            name="UC Berkeley · Master of Architecture",
            distinction="Apply from another field or document prior studio work",
            rule=(
                "Berkeley’s three-year professional route welcomes applicants from "
                "any undergraduate field. The committee decides who qualifies for "
                "the two-year route with advanced standing. It looks for relevant "
                "prior study, strong academic performance and substantial design "
                "studio work."
            ),
            action=(
                "Without an architecture degree, check college calculus and "
                "introductory physics including mechanics. You can apply while these "
                "courses are unfinished. Submit a single portfolio PDF. Berkeley "
                "suggests about 30 pages and 15 MB. For a furniture project, show "
                "how a sketch changed after you tested the first model."
            ),
            sources=(
                (
                    "Berkeley MArch routes and portfolio advice",
                    "https://ced.berkeley.edu/arch/degrees-admissions/master-of-architecture",
                ),
            ),
        ),
        Programme(
            university="university-of-california-berkeley-ucb",
            anchor="berkeley-ms",
            tracker_id="berkeley-40604-architecture-ms",
            name="UC Berkeley · MS in Architecture",
            distinction="Choose a research question and a writing sample",
            rule=(
                "The MS is a research degree open to applicants without an "
                "architecture degree. It does not confer a professional architecture "
                "qualification. The application checklist limits the writing sample "
                "to 50 pages."
            ),
            action=(
                "Choose a paper that shows how you used evidence to answer a "
                "question. Check the faculty you hope to work with. The checklist "
                "also asks for a portfolio if you want to work with Luisa Caldas or "
                "Simon Schleicher."
            ),
            sources=(
                (
                    "Berkeley MS research areas and application checklist",
                    "https://ced.berkeley.edu/arch/degrees-admissions/master-of-science",
                ),
            ),
        ),
        Programme(
            university="university-of-british-columbia",
            anchor="ubc",
            tracker_id="ubc-master-of-architecture-march",
            name="UBC Vancouver · Master of Architecture",
            distinction="Edit to a strict page count and file size",
            rule=(
                "UBC accepts a degree equivalent to a four-year UBC bachelor’s "
                "degree in any discipline. Its portfolio PDF must be under 10 MB, "
                "with a maximum of 20 letter-size pages or 10 spreads. The cover and "
                "table of contents are excluded from the page count."
            ),
            action=(
                "Show how an idea developed in two and three dimensions. Pair "
                "drawings with images of a model or a finished object. For a group "
                "project, identify precisely which work was yours. Check the "
                "exported file at reading size after compression."
            ),
            sources=(
                (
                    "UBC portfolio format and admissions",
                    "https://sala.ubc.ca/program/master-of-architecture/",
                ),
            ),
        ),
        Programme(
            university="lund-university",
            anchor="lund",
            tracker_id="lund-tamar-architecture-master-s-programme-master",
            name="Lund · Master’s Programme in Architecture",
            distinction=(
                "Check the architecture degree requirement before editing your PDF"
            ),
            rule=(
                "Lund requires a bachelor’s degree in architecture, English 6 and a "
                "portfolio showing your own design work. Submit one PDF of at most "
                "10 MB through Lund’s portfolio form."
            ),
            action=(
                "Put the application summary first. Include your statement of "
                "purpose on that page, along with the full degree title and "
                "university. Follow it with a CV of at most one page, then your "
                "portfolio. Keep this upload separate from your application through "
                "University Admissions in Sweden."
            ),
            sources=(
                (
                    "Lund academic requirements",
                    "https://www.lunduniversity.lu.se/study/architecture-masters-programme-TAMAR",
                ),
                (
                    "Lund portfolio order and submission form",
                    "https://www.lunduniversity.lu.se/study/architecture-masters-programme-TAMAR/admissiontest",
                ),
            ),
        ),
    ),
    question="Can I send the same 26-page furniture portfolio to every school?",
    example=(
        "Imagine you studied industrial design and have 26 pages of project work in "
        "a 12 MB file. That is within Berkeley’s suggested size for the MArch. For "
        "UBC, cut at least six pages of work and compress the PDF below 10 MB."
    ),
    takeaway=(
        "For Lund, check the degree requirement before doing any more layout work. "
        "If the question you really want to pursue is how daylight affects the use "
        "of a space, consider Berkeley’s research MS and identify a paper that "
        "demonstrates your analytical approach."
    ),
)
