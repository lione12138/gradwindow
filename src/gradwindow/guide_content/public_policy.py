"""Public policy entry requirements and worked application example."""

from . import Comparison, Programme

PUBLIC_POLICY = Comparison(
    slug="public-policy-masters-experience-and-writing-samples",
    label="Public policy",
    title="Public Policy Master’s Applications, Experience and Writing Samples",
    description=(
        "Compare Cambridge, HKUST, McGill and Toronto on work experience, "
        "internships, writing samples and quantitative preparation for a public "
        "policy master’s."
    ),
    reviewed="2027-01-01",
    subjects=("public-policy",),
    introduction=(
        "A policy internship might give you a topic for an essay, evidence for a "
        "personal statement and a supervisor who knows your work. Before attaching "
        "the report you helped write, check who must have written the sample and "
        "what the school wants to assess."
    ),
    programmes=(
        Programme(
            university="university-of-cambridge",
            anchor="cambridge",
            tracker_id="cambridge-public-policy-mphil",
            name="Cambridge · MPhil in Public Policy",
            distinction="Write an independent analysis of a policy problem",
            rule=(
                "Cambridge asks for a high UK 2:1 or equivalent and generally looks "
                "for at least two years of professional experience. It considers "
                "shorter records in exceptional cases. The school says admission is "
                "very unlikely while you are still completing your undergraduate "
                "degree."
            ),
            action=(
                "Prepare a separate statement of interest and a writing sample of at "
                "most 1,000 words. You must be the sole author of the sample. A "
                "policy brief or conventional essay can work. Identify a problem, "
                "explain who is affected and weigh a proposed response against an "
                "alternative."
            ),
            sources=(
                (
                    "Cambridge writing sample and application materials",
                    "https://www.bennettschool.cam.ac.uk/study/mphil-in-public-policy/mpp-how-to-apply/",
                ),
                (
                    "Cambridge professional experience guidance",
                    "https://www.bennettschool.cam.ac.uk/study/mphil-in-public-policy/mpp-faqs/",
                ),
            ),
        ),
        Programme(
            university="the-hong-kong-university-of-science-and-technology",
            anchor="hkust",
            tracker_id="hkust-master-of-public-policy-mpp",
            name="HKUST · Master of Public Policy",
            distinction=(
                "Use your internship to explain why you want professional training"
            ),
            rule=(
                "HKUST lists a bachelor’s degree with second-class honours. It gives "
                "favourable consideration to relevant jobs and internships. GMAT or "
                "GRE scores are encouraged and optional."
            ),
            action=(
                "In the statement of purpose, identify a policy decision you "
                "observed and a skill you needed to evaluate it. Explain how your "
                "role led you to seek that training. Keep a short account of your "
                "contribution ready in case you are invited to interview."
            ),
            sources=(
                (
                    "HKUST MPP programme-specific criteria",
                    "https://prog-crs.hkust.edu.hk/pgprog/2027-28/mpp",
                ),
            ),
        ),
        Programme(
            university="mcgill-university",
            anchor="mcgill",
            tracker_id="mcgill-public-policy-mpp",
            name="McGill · Master of Public Policy",
            distinction="Connect your experience to a career goal",
            rule=(
                "McGill lists two to three years of professional experience and "
                "familiarity with quantitative methods as preferred qualifications. "
                "A 3.6 out of 4.0 cumulative GPA is recommended. The published "
                "minimum is a 3.0 cumulative GPA or 3.2 over the last two years of "
                "full-time study on that scale."
            ),
            action=(
                "The 1,000-word personal statement asks how your background prepared "
                "you and how the MPP will help you reach your professional goals. "
                "Use a project to explain what you did, which responsibility you "
                "want next and what you still need to learn."
            ),
            sources=(
                (
                    "McGill academic minimums and statement",
                    "https://www.mcgill.ca/maxbellschool/mpp/admissions-guide",
                ),
            ),
        ),
        Programme(
            university="university-of-toronto",
            anchor="toronto",
            tracker_id="toronto-public-policy-mpp",
            name="Toronto · Master of Public Policy",
            distinction=(
                "Check your undergraduate institution and quantitative preparation"
            ),
            rule=(
                "Toronto requires the GRE for applicants who completed their "
                "undergraduate degree outside Canada. The relevant detail is where "
                "you earned the degree. Prior quantitative training is optional, "
                "though the school strongly recommends introductory economics plus "
                "introductory statistics or first-year calculus."
            ),
            action=(
                "Find those courses on your transcript and identify any gaps to "
                "review before enrolment. Keep the timing of experience clear. "
                "Toronto’s policy internship is part of the degree and usually takes "
                "place between the two years of study."
            ),
            sources=(
                (
                    "Toronto MPP preparation and internship",
                    "https://munkschool.utoronto.ca/mpp/application-faqs",
                ),
                (
                    "Toronto graduate admissions and GRE rule",
                    "https://www.sgs.utoronto.ca/programs/public-policy/",
                ),
            ),
        ),
    ),
    question="Can I submit the transit report I co-wrote during an internship?",
    example=(
        "Suppose you analysed bus access for a municipal team. You wrote the "
        "findings, a colleague drafted the recommendations and both names appear on "
        "the report. That report does not satisfy Cambridge’s sole-author "
        "requirement."
    ),
    takeaway=(
        "For Cambridge, write your own brief using public evidence and consider the "
        "trade-off between more frequent service and wider coverage. For HKUST or "
        "McGill, explain the analysis you personally contributed and how it shaped "
        "your plans. Keep confidential project data out of the application."
    ),
)
