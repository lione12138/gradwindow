"""Physics entry requirements and worked application example."""

from . import Comparison, Programme

PHYSICS = Comparison(
    slug="physics-masters-degree-and-credit-requirements",
    label="Physics",
    title=("Physics Master’s Entry Requirements for Physics and Engineering Graduates"),
    description=(
        "Compare physics MSc requirements at Aarhus, Freie Universität Berlin and "
        "CUHK. Check your degree subject, physics and maths credits, and laboratory "
        "experience."
    ),
    reviewed="2027-01-01",
    subjects=("physics",),
    introduction=(
        "Try two checks before adding up your credits. Does the department accept "
        "your degree subject? Does it set separate minimums for physics and "
        "mathematics? A strong mathematics record can still leave a gap in physics, "
        "particularly in experimental work."
    ),
    programmes=(
        Programme(
            university="aarhus-university",
            anchor="aarhus",
            tracker_id="aarhus-physics-master",
            name="Aarhus · MSc in Physics",
            distinction="Keep separate totals for physics and mathematics",
            rule=(
                "For the international qualification route, Aarhus checks "
                "comparability with a Danish bachelor’s degree of 180 ECTS. It lists "
                "60 ECTS in physics and astronomy and 30 ECTS in mathematics and "
                "statistics. The physics preparation should include experimental "
                "skills alongside mechanics, relativity, electromagnetism, quantum "
                "mechanics and the structure of matter and the universe."
            ),
            action=(
                "Create two columns on your course list. Put the credit value beside "
                "each topic you can document. For a mixed course, keep the syllabus "
                "with the entry and flag any uncertainty about how the university "
                "will allocate the credits."
            ),
            sources=(
                (
                    "Aarhus international and subject requirements",
                    "https://masters.au.dk/physics",
                ),
            ),
        ),
        Programme(
            university="freie-universit-t-berlin",
            anchor="berlin",
            tracker_id="fu-berlin-physics-msc",
            name="Freie Universität Berlin · MSc Physics",
            distinction=(
                "Check the physics degree itself and your laboratory training"
            ),
            rule=(
                "The department requires a physics bachelor’s degree equivalent to "
                "its own. Its FAQ specifically addresses applicants with degrees in "
                "engineering and chemistry. Those qualifications alone do not meet "
                "the degree condition. The admissions committee reviews the content "
                "and credit hours of the physics curriculum."
            ),
            action=(
                "Compare your theoretical and experimental modules with the Berlin "
                "curriculum. For each lab course, record the apparatus you set up, "
                "what you measured, how you interpreted the data and how you "
                "reported the results. Use this list to identify missing evidence in "
                "the course descriptions."
            ),
            sources=(
                (
                    "Berlin Physics equivalence FAQ",
                    "https://www.physik.fu-berlin.de/en/studium/master/Master-FAQ/index.html",
                ),
                (
                    "University admission requirements",
                    "https://www.fu-berlin.de/en/studium/studienangebot/master/physics/index.html",
                ),
            ),
        ),
        Programme(
            university="the-chinese-university-of-hong-kong",
            anchor="cuhk",
            tracker_id="cuhk-physics-msc",
            name="CUHK · MSc in Physics",
            distinction="Check the science or engineering route",
            rule=(
                "CUHK explicitly accepts science and engineering backgrounds. "
                "Applicants from other disciplines need sufficient preparation in "
                "physics. The department normally expects second-class honours or an "
                "overall average of B or above, alongside the Graduate School’s "
                "general requirements."
            ),
            action=(
                "Check whether the transcript explains the grading system. Follow "
                "the department’s instructions for additional proof if it does not. "
                "Upload the CV and personal statement under Others and enter two "
                "referees’ details after paying the application fee."
            ),
            sources=(
                (
                    "CUHK Physics application materials",
                    "https://phy.cuhk.edu.hk/postgraduate-admissions/msc-in-physics/",
                ),
                (
                    "CUHK degree and grade conditions",
                    "https://www.gs.cuhk.edu.hk/programmes/science/msc-physics",
                ),
            ),
        ),
    ),
    question="I have 90 ECTS across maths and physics. Is that enough?",
    example=(
        "An electrical engineering graduate has 55 ECTS in physics and astronomy and "
        "35 in mathematics and statistics. The sum is 90. The physics column still "
        "falls five credits short of Aarhus’s stated requirement. The extra five "
        "maths credits cannot establish that physics coursework."
    ),
    takeaway=(
        "Check whether an interdisciplinary lab contains additional physics that you "
        "have yet to document. Keep the original credit allocation visible. For this "
        "engineering graduate, CUHK lists the degree field explicitly, while Berlin "
        "first asks for a physics degree."
    ),
)
