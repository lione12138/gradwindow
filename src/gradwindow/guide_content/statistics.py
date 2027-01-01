"""Statistics entry requirements and worked application example."""

from . import Comparison, Programme

STATISTICS = Comparison(
    slug="statistics-masters-maths-and-probability-prerequisites",
    label="Statistics",
    title="Statistics Master’s Prerequisites in Maths and Probability",
    description=(
        "Compare statistics MSc prerequisites at Glasgow, Manchester and UBC. See "
        "when a single course can count towards both probability and statistics "
        "requirements."
    ),
    reviewed="2027-01-01",
    subjects=("statistics",),
    introduction=(
        "Take a transcript and the syllabus for your most advanced statistics "
        "course. Glasgow asks what share of your modules involved university maths. "
        "Manchester looks for specific sequences. UBC also asks whether you can "
        "apply statistical methods in R."
    ),
    programmes=(
        Programme(
            university="university-of-glasgow",
            anchor="glasgow",
            tracker_id="glasgow-statistics-msc",
            name="Glasgow · Statistics MSc",
            distinction="Count credit-bearing maths modules",
            rule=(
                "Glasgow normally asks for a UK 2:1 or equivalent with substantial "
                "mathematics. At least 20% of the credit-bearing modules should "
                "cover university-level mathematics, with a passing average. The "
                "university lists examples of accepted subjects."
            ),
            action=(
                "With 25 credit-bearing modules, five accepted maths modules would "
                "reach 20%. Count each module once. Keep the credit values too, "
                "especially if your courses have different weights. Recent graduates "
                "of Glasgow’s own undergraduate Statistics programme should check "
                "its exclusion for overlapping study."
            ),
            sources=(
                (
                    "Glasgow module list and exceptions",
                    "https://www.gla.ac.uk/postgraduate/taught/statistics/",
                ),
            ),
        ),
        Programme(
            university="the-university-of-manchester",
            anchor="manchester",
            tracker_id="manchester-msc-statistics",
            name="Manchester · MSc Statistics",
            distinction="Map two probability courses and two statistics courses",
            rule=(
                "Manchester normally expects a strong UK 2:1 or first, or its "
                "equivalent, in mathematics or a mathematically substantial degree. "
                "The minimum background includes calculus or mathematical analysis, "
                "linear algebra, two courses in probability and two in statistics."
            ),
            action=(
                "A Mathematical Statistics course may cover one place in each "
                "sequence, depending on its syllabus. If your transcript says "
                "Advanced Mathematics, show how much of that course covered calculus "
                "and linear algebra. Use the published topic examples when "
                "annotating your syllabus."
            ),
            sources=(
                (
                    "Manchester minimum courses and syllabus examples",
                    "https://www.manchester.ac.uk/study/masters/courses/list/02362/msc-statistics/",
                ),
            ),
        ),
        Programme(
            university="university-of-british-columbia",
            anchor="ubc",
            tracker_id="ubc-master-of-science-in-statistics-msc",
            name="UBC Vancouver · MSc in Statistics",
            distinction="Identify applied coursework and your experience using R",
            rule=(
                "UBC lists multivariable calculus, linear algebra, probability, "
                "introductory statistical methods and statistical inference. Its "
                "applied preparation includes regression or experimental design and "
                "analysis of variance. You should be familiar with R."
            ),
            action=(
                "Locate an assignment where you fitted a model and explained the "
                "result. Note which steps you carried out in R and what you learned "
                "from the output. For references, follow the Statistics department’s "
                "requirement for three letters, even if you have seen a lower "
                "university minimum."
            ),
            sources=(
                (
                    "UBC MSc preparation and references",
                    "https://www.stat.ubc.ca/graduate-admissions",
                ),
            ),
        ),
    ),
    question="Can one Mathematical Statistics course count twice?",
    example=(
        "Suppose you took Probability, Introductory Statistics and Mathematical "
        "Statistics. For Manchester, split the last syllabus into probability topics "
        "such as joint distributions and statistics topics such as estimation and "
        "hypothesis tests. The department can then assess whether it covers the "
        "second course in both sequences."
    ),
    takeaway=(
        "On the Glasgow calculation that course remains one module. For UBC, check "
        "separately where you studied regression or experimental design. A course on "
        "estimation alone leaves that question open."
    ),
)
