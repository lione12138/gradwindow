"""Reviewed programme examples for applicants, independent of window publication."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Programme:
    university: str
    anchor: str
    name: str
    distinction: str
    rule: str
    action: str
    sources: tuple[tuple[str, str], ...]
    tracker_id: str | None = None


@dataclass(frozen=True)
class Comparison:
    slug: str
    label: str
    title: str
    description: str
    reviewed: str
    subjects: tuple[str, ...]
    introduction: str
    programmes: tuple[Programme, ...]
    question: str
    example: str
    takeaway: str


COMPUTER_SCIENCE = Comparison(
    slug="computer-science-masters-conversion-or-advanced",
    label="Computer science",
    title="Computer Science Master’s Degrees for Career Changers and CS Graduates",
    description=(
        "Compare UCL and Bristol conversion degrees with Manchester’s advanced computer science "
        "MSc. Check subject exclusions, maths evidence and prior computing study."
    ),
    reviewed="2026-12-31",
    subjects=("computer-science", "advanced-computer-science"),
    introduction=(
        "A software engineering degree can rule you out of a conversion course. A few coding "
        "modules may still leave you short of the background for an advanced MSc. Start with "
        "the subject of your first degree, then check what each department counts as computing."
    ),
    programmes=(
        Programme(
            university="ucl-university-college-london",
            anchor="ucl",
            name="UCL · Computer Science MSc",
            distinction="Changing fields with evidence of mathematics",
            rule=(
                "UCL’s conversion course asks for a UK 2:1 or international equivalent in a "
                "subject outside computer science and IT. The exclusion also covers fields "
                "such as machine learning, artificial intelligence and software engineering. "
                "You need analytical skills and maths at least at A-level standard."
            ),
            action=(
                "If your qualifications do not include A-level maths, point to the relevant "
                "university modules on your CV. Include the topics and marks so the reader "
                "can see what a broad title such as Quantitative Methods covered."
            ),
            sources=(
                (
                    "UCL entry and application requirements",
                    "https://www.ucl.ac.uk/study/prospective-students/graduate/courses/computer-science-msc",
                ),
            ),
        ),
        Programme(
            university="university-of-bristol",
            anchor="bristol",
            name="Bristol · MSc Computer Science (Conversion)",
            distinction="Check the exclusions even for a non-CS degree",
            rule=(
                "Bristol typically expects a 2:1 or equivalent in an unrelated subject. Its "
                "list of excluded backgrounds includes actuarial science, computer engineering, "
                "intelligent science and technology, and software engineering."
            ),
            action=(
                "Check the department’s list before investing time in a statement. "
                "Bristol recommends trying an introductory programming course. You can use "
                "that exercise to decide whether you enjoy debugging and writing code."
            ),
            sources=(
                (
                    "Bristol conversion course",
                    "https://www.bristol.ac.uk/study/postgraduate/taught/msc-computer-science-conversion/",
                ),
            ),
        ),
        Programme(
            university="the-university-of-manchester",
            anchor="manchester",
            name="Manchester · MSc Advanced Computer Science",
            tracker_id="manchester-msc-advanced-computer-science",
            distinction="An existing computer science degree with substantial CS content",
            rule=(
                "Manchester describes successful applicants as typically holding a first-class "
                "degree in computer science or an overseas equivalent, with at least half of "
                "the degree content in computer science. It looks at results in relevant subjects "
                "and expects a strong foundation in programming and software development."
            ),
            action=(
                "List your computing modules with their credit weights and grades. Flag mixed "
                "modules separately and keep the syllabuses. Use Manchester’s country-specific "
                "equivalencies when interpreting the UK classification."
            ),
            sources=(
                (
                    "Manchester academic requirements",
                    "https://www.manchester.ac.uk/study/masters/courses/list/21573/msc-advanced-computer-science/",
                ),
            ),
        ),
    ),
    question="My degree combines maths and computing. Which route should I check?",
    example=(
        "Suppose 45 of your 100 equally weighted units are clearly computing and a further "
        "10 cover numerical methods. Counting the mixed units makes the difference between "
        "45% and 55%. Keep them in a separate column until the department confirms how "
        "it treats them. The degree subject itself still matters."
    ),
    takeaway=(
        "Send admissions your exact degree title and a short breakdown. Ask whether your "
        "computing content excludes you from the conversion route or meets the background "
        "expected for the advanced course. Name the specific MSc in each enquiry."
    ),
)


ARTIFICIAL_INTELLIGENCE = Comparison(
    slug="artificial-intelligence-masters-prerequisites",
    label="Artificial intelligence",
    title="AI Master’s Prerequisites for Maths and Programming",
    description=(
        "Compare AI master’s entry requirements at Imperial, Edinburgh and Bath. Find out "
        "when a programming module, maths credits or prior computing experience matters."
    ),
    reviewed="2026-12-31",
    subjects=("artificial-intelligence",),
    introduction=(
        "If you learned Python independently, check whether the programme accepts evidence "
        "of skill or asks for a programming course within your degree. The difference can "
        "change your shortlist even when you have strong maths grades."
    ),
    programmes=(
        Programme(
            university="imperial-college-london",
            anchor="imperial",
            name="Imperial · MSc Artificial Intelligence",
            tracker_id="imperial-artificial-intelligence-msc",
            distinction="Strong mathematics with limited computing study",
            rule=(
                "Imperial asks for a first-class degree or equivalent with substantial maths. "
                "Examples include mathematics, physics, engineering and economics. The course "
                "provides intensive programming training for students with little previous "
                "academic experience in computing."
            ),
            action=(
                "Identify your linear algebra, calculus, probability and statistics modules. "
                "If your degree already covered substantial computing, Imperial suggests "
                "looking at its separate MSc Computing (Artificial Intelligence and Machine "
                "Learning) as well."
            ),
            sources=(
                (
                    "Imperial course and background guidance",
                    "https://www.imperial.ac.uk/study/courses/postgraduate-taught/artificial-intelligence/",
                ),
            ),
        ),
        Programme(
            university="university-of-edinburgh",
            anchor="edinburgh",
            name="Edinburgh · Artificial Intelligence MSc",
            distinction="A programming course within your degree and 30 ECTS of maths",
            rule=(
                "Edinburgh asks for a UK 2:1 or equivalent in one of its listed disciplines. "
                "During your degree you must have completed a programming course in an "
                "accepted language, such as Python, Java or R, and mathematics equivalent "
                "to 60 Scottish SCQF credits or 30 ECTS."
            ),
            action=(
                "Mark the programming course on your transcript. For maths, check coverage "
                "of calculus, linear algebra, discrete maths and reasoning, probability and "
                "statistics. If your transcript uses another credit system, include its "
                "official explanation when asking how the credits compare."
            ),
            sources=(
                (
                    "Edinburgh entry requirements",
                    "https://study.ed.ac.uk/programmes/postgraduate-taught/107-artificial-intelligence",
                ),
            ),
        ),
        Programme(
            university="university-of-bath",
            anchor="bath",
            name="Bath · Artificial Intelligence MSc",
            tracker_id="bath-artificial-intelligence-msc-on-campus-msc",
            distinction="Show what you can do with maths and code",
            rule=(
                "Bath typically asks for at least a UK 2:2 or equivalent in a numerate subject. "
                "Applicants should be comfortable with calculus and linear algebra, familiar "
                "with probability and statistics, and able to demonstrate a sound programming "
                "foundation."
            ),
            action=(
                "Pick a graded project where you implemented a method and interpreted the "
                "output. Pair it with a transcript entry that shows the underlying maths. "
                "Check Bath’s country selector for the qualifications that apply to you."
            ),
            sources=(
                (
                    "Bath academic and technical background",
                    "https://www.bath.ac.uk/courses/postgraduate-2027/taught-postgraduate-courses/msc-artificial-intelligence/",
                ),
            ),
        ),
    ),
    question="I used Python in my dissertation. Does that count as a course?",
    example=(
        "A dissertation can show that you wrote code, but its title may say little about "
        "formal programming instruction. For Edinburgh, find the assessed module where you "
        "learned the language. If the only instruction was embedded in a research methods "
        "course, ask whether its syllabus and assessment meet the course requirement."
    ),
    takeaway=(
        "Keep the transcript, module description and a short account of your own code "
        "together. Use the evidence each application asks for and leave out unrequested files."
    ),
)


FINANCE = Comparison(
    slug="finance-masters-work-experience-and-tests",
    label="Finance",
    title="Finance Master’s Applications, Work Experience and GMAT or GRE Rules",
    description=(
        "Check which finance degrees welcome recent graduates, how Cambridge counts experience "
        "and when LSE or Oxford requires GMAT or GRE scores."
    ),
    reviewed="2026-12-31",
    subjects=("finance", "financial-economics"),
    introduction=(
        "For a recent graduate, the biggest difference between these courses is when you "
        "can apply. LSE and Oxford accept applicants without full-time experience. "
        "Cambridge Judge’s MFin is designed for people who have already worked in finance. "
        "Check the degree name before booking a test."
    ),
    programmes=(
        Programme(
            university="london-school-of-economics-and-political-science-lse",
            anchor="lse",
            name="LSE · MSc Finance (full-time)",
            distinction="Your undergraduate degree determines the test rule",
            rule=(
                "LSE accepts a UK 2:1 or equivalent in any subject with strong quantitative "
                "ability and at least A-level mathematics or equivalent. Prior employment "
                "is optional. Applicants without a UK undergraduate degree must submit "
                "GMAT or GRE scores. LSE strongly prefers the GMAT."
            ),
            action=(
                "For holders of UK undergraduate degrees, LSE recommends the GMAT, especially "
                "when the transcript gives limited evidence of quantitative skills. Use the "
                "degree you hold to check this rule, regardless of your citizenship."
            ),
            sources=(
                (
                    "LSE Finance entry and test requirements",
                    "https://www.lse.ac.uk/study-at-lse/graduate/msc-finance-full-time",
                ),
            ),
        ),
        Programme(
            university="university-of-cambridge",
            anchor="cambridge",
            name="Cambridge Judge · Master of Finance",
            distinction="Count full-time finance experience after graduation",
            rule=(
                "Cambridge expects a high 2:1 or equivalent and at least two years of "
                "full-time work after graduation in a core finance or finance-related role "
                "by the programme start. Undergraduate internships do not count. "
                "Part-time work usually falls outside the requirement."
            ),
            action=(
                "Put your graduation date beside each role’s start and end dates. For a "
                "mixed role, explain the finance decisions you handled. Contact the team "
                "about unusual employment arrangements before counting them."
            ),
            sources=(
                (
                    "Cambridge MFin admissions",
                    "https://www.jbs.cam.ac.uk/masters-degrees/master-of-finance/apply/",
                ),
                (
                    "How experience is counted",
                    "https://www.jbs.cam.ac.uk/masters-degrees/master-of-finance/faqs/",
                ),
            ),
        ),
        Programme(
            university="university-of-oxford",
            anchor="oxford",
            name="Oxford Saïd · MSc in Financial Economics",
            distinction="A related degree with two score delivery steps",
            rule=(
                "Oxford asks for a first or strong upper second-class degree or equivalent. "
                "Full-time work is optional. A valid GMAT or GRE General score is compulsory, "
                "with no waiver. The school publishes class averages without setting a minimum "
                "test score."
            ),
            action=(
                "Before your chosen deadline, share official scores through the test provider "
                "and upload the requested report or screenshot to the application portal. "
                "Check that your name and every component score are visible."
            ),
            sources=(
                (
                    "Oxford MFE application requirements",
                    "https://www.sbs.ox.ac.uk/programmes/degrees/msc-financial-economics/application-requirements",
                ),
            ),
        ),
    ),
    question="Can a six-month internship bring me up to two years?",
    example=(
        "Suppose you will have worked for 18 months in a qualifying full-time finance role "
        "by the Cambridge MFin start date. A six-month placement during your undergraduate "
        "degree leaves the qualifying total at 18 months. Keep the placement on your CV "
        "as evidence of what you learned."
    ),
    takeaway=(
        "If you want to start sooner, check the LSE and Oxford academic and test rules "
        "separately. Order any score reports early enough to verify both delivery and receipt."
    ),
)


BUSINESS_ANALYTICS = Comparison(
    slug="business-analytics-masters-quantitative-background",
    label="Business analytics",
    title="Business Analytics Master’s Applications and Quantitative Experience",
    description=(
        "Compare MIT Sloan, Imperial and UT Austin on maths preparation, programming experience "
        "and recommendations. See how to explain a quantitative project."
    ),
    reviewed="2026-12-31",
    subjects=("business-analytics",),
    introduction=(
        "Can programming at work fill a gap on your transcript? UT Austin explicitly "
        "allows professional programming experience. Imperial asks you to describe your "
        "quantitative preparation. MIT Sloan also wants someone who can evaluate it. "
        "Start by separating your taught modules, practical work and references."
    ),
    programmes=(
        Programme(
            university="massachusetts-institute-of-technology-mit",
            anchor="mit",
            name="MIT Sloan · Master of Business Analytics",
            distinction="Choose a referee who has seen your quantitative work",
            rule=(
                "MIT strongly recommends a grounding in linear algebra, probability, calculus "
                "and programming. These are recommended areas of preparation. Its MBAn "
                "application requires three letters, including one that addresses quantitative "
                "ability."
            ),
            action=(
                "Current students need three academic letters from their current institution. "
                "Full-time professionals need two academic letters and one from their current "
                "or most recent employer. Ask a writer who saw you choose a method and "
                "evaluate the result."
            ),
            sources=(
                (
                    "MIT recommendation instructions",
                    "https://mitsloan.mit.edu/master-of-business-analytics/admissions/how-to-apply",
                ),
                (
                    "Suggested preparation",
                    "https://mitsloan.mit.edu/master-of-business-analytics/admissions/frequently-asked-questions",
                ),
            ),
        ),
        Programme(
            university="imperial-college-london",
            anchor="imperial",
            name="Imperial · MSc Business Analytics & AI",
            distinction="Describe the content behind quantitative module titles",
            rule=(
                "Imperial looks for extensive quantitative study. It typically expects "
                "coverage of at least two areas among probability, statistics, advanced "
                "calculus and linear algebra. Check the degree requirements for your "
                "qualification before drafting the application."
            ),
            action=(
                "Use the Quantitative Experience Statement to identify your most advanced "
                "courses and the topics you studied. Explain any additional quantitative "
                "work in a job. Describe the method you used and why you chose it."
            ),
            sources=(
                (
                    "Imperial entry and quantitative experience guidance",
                    "https://www.imperial.ac.uk/business-school/study/masters/business-analytics/",
                ),
            ),
        ),
        Programme(
            university="university-of-texas-at-austin",
            anchor="ut-austin",
            name="UT Austin McCombs · MS Business Analytics and AI (on campus)",
            distinction="Separate the two maths courses from the programming requirement",
            rule=(
                "For the on-campus route, check your undergraduate coursework against at "
                "least one semester each of calculus and statistics. For programming, "
                "McCombs accepts university coursework or professional experience."
            ),
            action=(
                "If a broad course name hides your maths preparation, use the academic "
                "supplement to identify the relevant content. For professional programming, "
                "give a specific example of code you wrote, what it processed and how you "
                "checked it."
            ),
            sources=(
                (
                    "McCombs on-campus prerequisites",
                    "https://www.mccombs.utexas.edu/graduate/specialized-masters/ms-business-analytics-and-artificial-intelligence/on-campus/admissions",
                ),
                (
                    "Academic supplements",
                    "https://www.mccombs.utexas.edu/graduate/specialized-masters/ms-business-analytics-and-artificial-intelligence/on-campus/admissions/application-process/",
                ),
            ),
        ),
    ),
    question="How would I explain a sales forecasting project?",
    example=(
        "A useful example might read, “I wrote a Python script to forecast weekly orders. "
        "I compared errors against a seasonal baseline on eight weeks of held-out sales. "
        "Errors rose during promotions, so I reported those weeks separately to the buyer.” "
        "Use only details that describe your own contribution."
    ),
    takeaway=(
        "For each application, decide which part belongs in the form, which course on "
        "your transcript supports it and who can confirm your role. The two degrees with "
        "AI in their titles may appear separately from Business Analytics in the tracker."
    ),
)


ECONOMICS = Comparison(
    slug="economics-masters-one-or-two-years",
    label="Economics",
    title="Economics Master’s Entry Routes for Economics and STEM Graduates",
    description=(
        "Compare one-year and two-year economics routes at LSE with Warwick and Cambridge. "
        "Check your maths, microeconomics, macroeconomics, econometrics and GRE evidence."
    ),
    reviewed="2026-12-31",
    subjects=("economics",),
    introduction=(
        "Start with three transcript entries. Can you point to intermediate microeconomics, "
        "intermediate macroeconomics and econometrics? If your degree was mathematically "
        "demanding but covered little economic theory, compare LSE’s two-year route with "
        "Warwick’s direct STEM route."
    ),
    programmes=(
        Programme(
            university="london-school-of-economics-and-political-science-lse",
            anchor="lse",
            name="LSE · MSc Economics",
            distinction="One year with an economics background",
            rule=(
                "LSE asks for first-class honours in economics or equivalent with substantial "
                "economics and quantitative study. Successful applicants typically have strong "
                "results in advanced calculus and linear algebra, econometrics and statistics, "
                "and intermediate microeconomics and macroeconomics."
            ),
            action=(
                "Record the length and level of each sequence. LSE requires the GRE if "
                "you do not hold a UK undergraduate degree in economics. Check both the "
                "subject and the qualification when deciding whether that applies."
            ),
            sources=(
                (
                    "LSE one-year entry requirements",
                    "https://www.lse.ac.uk/study-at-lse/graduate/msc-economics",
                ),
            ),
        ),
        Programme(
            university="london-school-of-economics-and-political-science-lse",
            anchor="lse-two-year",
            name="LSE · MSc Economics (two-year programme)",
            distinction="Build the economic theory missing from a quantitative degree",
            rule=(
                "This route can suit applicants with a strong quantitative background and "
                "limited economics training. LSE requires a first-class degree or equivalent, "
                "two semesters of university mathematics and a GRE score from every applicant."
            ),
            action=(
                "Identify the two semesters on your record. Review the introductory year "
                "and its progression conditions before committing to the second year. "
                "Allow for both years when planning tuition and time away from work."
            ),
            sources=(
                (
                    "LSE two-year entry and progression",
                    "https://www.lse.ac.uk/study-at-lse/graduate/msc-economics-two-year-programme",
                ),
            ),
        ),
        Programme(
            university="the-university-of-warwick",
            anchor="warwick",
            name="Warwick · MSc Economics",
            tracker_id="warwick-economics-msc",
            distinction="A direct application route for STEM graduates",
            rule=(
                "Warwick considers economics, related subjects and STEM degrees. It expects "
                "a UK first or 2:1, or equivalent. STEM graduates can apply directly and "
                "should show strong quantitative preparation."
            ),
            action=(
                "For a STEM degree, identify results in topics such as differential equations, "
                "linear algebra, probability and statistics. For economics, show the level of "
                "your microeconomics, macroeconomics, maths and econometrics or statistics."
            ),
            sources=(
                (
                    "Warwick's guidance by degree background",
                    "https://warwick.ac.uk/study/postgraduate/courses/msc-economics/",
                ),
            ),
        ),
        Programme(
            university="university-of-cambridge",
            anchor="cambridge",
            name="Cambridge · MPhil in Economics",
            tracker_id="cambridge-economics-mphil",
            distinction="Check for intermediate theory and econometrics",
            rule=(
                "Cambridge expects a high UK 2:1 or equivalent in economics, including "
                "intermediate microeconomics, macroeconomics and econometrics. A background "
                "in business management or accounting alone is insufficient."
            ),
            action=(
                "Check whether your module descriptions show multivariable calculus, "
                "constrained optimisation and matrix algebra. If your degree has a broader "
                "title, identify the actual economics sequence before enquiring."
            ),
            sources=(
                (
                    "Cambridge Faculty of Economics requirements",
                    "https://www.econ.cam.ac.uk/apply/postgraduate/courses/mphil-economics/entry-requirements",
                ),
            ),
        ),
    ),
    question="I studied engineering and took one economics elective. Where do I start?",
    example=(
        "Imagine a transcript with two semesters of university maths, strong statistics "
        "and one introductory economics course. Start by checking the grade and GRE "
        "conditions for LSE’s two-year programme and the quantitative expectations for "
        "Warwick’s direct route. An introductory elective alone leaves the intermediate "
        "theory evidence unresolved."
    ),
    takeaway=(
        "Create one line for each topic with the module code, level, credit weight and "
        "grade. Where a course combined several topics, record the syllabus sections so "
        "you can answer a department’s follow-up question precisely."
    ),
)


MECHANICAL_ENGINEERING = Comparison(
    slug="mechanical-engineering-masters-prerequisites",
    label="Mechanical engineering",
    title="Mechanical Engineering Master’s Prerequisites and Research Routes",
    description=(
        "Compare UCL and Glasgow coursework requirements with the UBC Vancouver "
        "MASc. Check fluid dynamics, maths modules and when to contact a research "
        "supervisor."
    ),
    reviewed="2027-01-01",
    subjects=("mechanical-engineering",),
    introduction=(
        "Start with your transcript and the kind of project you want to finish. UCL "
        "singles out fluid dynamics. Glasgow checks a combination of modules. At UBC "
        "Vancouver, you also need to explain whose research you would like to join."
    ),
    programmes=(
        Programme(
            university="ucl-university-college-london",
            anchor="ucl",
            tracker_id="ucl-mechanical-engineering-msc",
            name="UCL · Mechanical Engineering MSc",
            distinction="Find the fluid dynamics content on your transcript",
            rule=(
                "UCL normally asks for a UK 2:1 or equivalent in a suitable "
                "engineering subject and considers other backgrounds. Prior study of "
                "fluid dynamics is compulsory. Thermodynamics and control are "
                "desirable."
            ),
            action=(
                "Still finishing your degree? Include your completed and current "
                "subjects. If fluid dynamics sits inside a broader course, find the "
                "syllabus section and how it was assessed. Ask the department about "
                "any ambiguity before relying on the module."
            ),
            sources=(
                (
                    "UCL entry requirements",
                    "https://www.ucl.ac.uk/study/prospective-students/graduate/courses/mechanical-engineering-msc",
                ),
            ),
        ),
        Programme(
            university="university-of-glasgow",
            anchor="glasgow",
            tracker_id="glasgow-mechanical-engineering-msc",
            name="Glasgow · Mechanical Engineering MSc",
            distinction=(
                "Check three credit-bearing modules across maths and mechanics"
            ),
            rule=(
                "The usual route requires a UK 2:1 or equivalent in engineering, "
                "computing science, physical sciences or mathematics. Glasgow looks "
                "for at least three credit-bearing modules across mathematics or "
                "engineering mathematics and mechanical engineering subjects, with a "
                "passing average."
            ),
            action=(
                "Match course titles to the department’s examples. Calculus, "
                "engineering materials and heat transfer are on its lists. Record "
                "each module once, along with its credit value and grade. Glasgow "
                "also considers a 2:2 with a 2:1 average in accepted subjects."
            ),
            sources=(
                (
                    "Glasgow module lists and grade rules",
                    "https://www.gla.ac.uk/postgraduate/taught/mechanicalengineering/",
                ),
            ),
        ),
        Programme(
            university="university-of-british-columbia",
            anchor="ubc",
            tracker_id="ubc-master-of-applied-science-in-mechanical-engineering-masc",
            name="UBC Vancouver · MASc in Mechanical Engineering",
            distinction="Identify potential supervisors for a thesis",
            rule=(
                "The MASc includes a supervised research thesis. UBC asks you to "
                "identify faculty members whose work interests you. It encourages "
                "contact and allows you to apply without a supervisor’s prior "
                "commitment. The application needs two references."
            ),
            action=(
                "Read a recent paper from a potential supervisor. Pick one question "
                "it leaves open and identify a method you have already used that "
                "might help answer it. Use that connection to explain your choice of "
                "lab."
            ),
            sources=(
                (
                    "UBC MASc supervision and references",
                    "https://www.grad.ubc.ca/prospective-students/graduate-degree-programs/master-of-applied-science-mechanical-engineering",
                ),
            ),
        ),
    ),
    question="I took heat transfer. Does that cover fluid dynamics?",
    example=(
        "Suppose your transcript lists calculus, engineering materials and heat "
        "transfer. You have three candidates for Glasgow’s module check. The same "
        "titles leave UCL’s fluid dynamics requirement unresolved."
    ),
    takeaway=(
        "Look for a graded unit on fluid flow. If you find one, note the course "
        "code, the topics and the assessment. If the course only covered heat "
        "conduction in solids, ask UCL what additional preparation it would accept."
    ),
)


CIVIL_ENGINEERING = Comparison(
    slug="civil-engineering-masters-degree-and-references",
    label="Civil engineering",
    title="Civil Engineering Master’s Degrees, References and Research Options",
    description=(
        "Compare civil engineering entry routes at Birmingham, PolyU and McMaster. "
        "Check degree equivalence, academic references and the difference between an "
        "MASc and an MEng."
    ),
    reviewed="2027-01-01",
    subjects=("civil-engineering",),
    introduction=(
        "A site manager can explain what you did on a construction project. A "
        "lecturer can assess how you approached a difficult design problem. Before "
        "asking either for a letter, check whose assessment the programme accepts."
    ),
    programmes=(
        Programme(
            university="university-of-birmingham",
            anchor="birmingham",
            tracker_id="birmingham-civil-engineering-msc",
            name="Birmingham · Civil Engineering MSc",
            distinction="Check whether a related non-engineering degree fits",
            rule=(
                "Birmingham lists a UK 2:2 honours degree in civil engineering or a "
                "relevant non-engineering subject. It also considers industry "
                "experience and professional status such as Chartered Engineer or "
                "Incorporated Engineer."
            ),
            action=(
                "If you studied a neighbouring subject, connect one module to a "
                "civil engineering task. For example, describe how you used soil "
                "data to interpret a ground investigation. Ask the department about "
                "relevance before assuming professional experience covers an "
                "academic gap."
            ),
            sources=(
                (
                    "Birmingham degree and experience criteria",
                    "https://www.birmingham.ac.uk/study/postgraduate/subjects/civil-engineering-courses/civil-engineering-msc",
                ),
            ),
        ),
        Programme(
            university="the-hong-kong-polytechnic-university",
            anchor="polyu",
            tracker_id="polyu-civil-engineering-msc",
            name="PolyU · MSc in Civil Engineering",
            distinction="Separate degree evidence from optional professional support",
            rule=(
                "PolyU asks for an honours bachelor’s degree in civil engineering or "
                "an equivalent qualification, plus its English language requirement. "
                "The document list marks the transcript or certificate as required. "
                "An employer’s recommendation and a personal statement are optional."
            ),
            action=(
                "Resolve qualification equivalence first. If a manager can describe "
                "your responsibilities on site, their letter can add context. PolyU "
                "also allows copies of professional qualifications or a "
                "recommendation from a professional institution."
            ),
            sources=(
                (
                    "PolyU admissions and supporting documents",
                    "https://www.polyu.edu.hk/study/pg/tpg/2027/31077-cfm-cpm",
                ),
            ),
        ),
        Programme(
            university="mcmaster-university",
            anchor="mcmaster-masc",
            tracker_id="mcmaster-civil-engineering-masc",
            name="McMaster · Civil Engineering MASc",
            distinction="Plan for a thesis and two academic referees",
            rule=(
                "McMaster lists a four-year honours degree in engineering or "
                "science, or an equivalent qualification, and a minimum B (75%). The "
                "research route includes a thesis and defence. Two instructors "
                "familiar with your academic work must provide the references."
            ),
            action=(
                "Ask a project adviser who taught you and a second instructor. Enter "
                "their contact details so McMaster can request the letters directly. "
                "Applicants cannot upload the references themselves. Use the "
                "one-page statement of interest to identify the research question "
                "you want to pursue."
            ),
            sources=(
                (
                    "McMaster MASc requirements and referee process",
                    "https://www.eng.mcmaster.ca/civil/degree-options/civil-engineering-masc/",
                ),
            ),
        ),
        Programme(
            university="mcmaster-university",
            anchor="mcmaster-meng",
            tracker_id="mcmaster-civil-engineering-meng",
            name="McMaster · Civil Engineering MEng",
            distinction="Choose coursework and an independent project report",
            rule=(
                "The MEng combines the equivalent of eight graduate half courses "
                "with a report based on independent study. McMaster lists the same "
                "four-year honours background in engineering or science or its "
                "equivalent, minimum B (75%) and two academic references for this "
                "route."
            ),
            action=(
                "Explain a technical problem you want to solve through coursework "
                "and a project. Prepare the one-page statement of interest and PDF "
                "copies of official transcripts from every postsecondary institution "
                "you attended."
            ),
            sources=(
                (
                    "McMaster MEng project and application documents",
                    "https://www.eng.mcmaster.ca/civil/degree-options/civil-engineering-meng/",
                ),
            ),
        ),
    ),
    question="Will a site manager’s letter work for a geology graduate?",
    example=(
        "Imagine a geology graduate with two years on a tunnelling project. A "
        "manager can document the work for PolyU, which still needs an equivalent "
        "qualification. At Birmingham, the first question is whether the geology "
        "degree is relevant to the course."
    ),
    takeaway=(
        "For either McMaster route, check the four-year science degree requirement "
        "and ask two instructors for academic references. If you have been away from "
        "university, send each lecturer your project title, module result and a "
        "short update on your work."
    ),
)


PUBLIC_HEALTH = Comparison(
    slug="public-health-masters-work-experience",
    label="Public health",
    title="MPH Work Experience and Entry Requirements for Public Health",
    description=(
        "Find out how Brown’s online MPH sets its work requirement, how Lund "
        "evaluates jobs outside healthcare and which degrees Glasgow considers for "
        "public health."
    ),
    reviewed="2027-01-01",
    subjects=("public-health",),
    introduction=(
        "Before you count months of experience, check the delivery format on the "
        "application. Brown sets a work requirement for its online MPH. Lund asks "
        "how your work relates to population health. Glasgow lists the academic "
        "backgrounds it accepts."
    ),
    programmes=(
        Programme(
            university="brown-university",
            anchor="brown",
            tracker_id="brown-public-health-online-mph",
            name="Brown · Online Master of Public Health",
            distinction="Check your experience at the time of application",
            rule=(
                "Brown requires at least one year of work experience to apply for "
                "the online MPH. The school distinguishes this from its on-campus "
                "MPH. The online application asks how long you have worked since "
                "your bachelor’s degree and how that work prepared you."
            ),
            action=(
                "Write down your graduation date and the start and end of each role. "
                "Prepare a CV and three recommendations. Brown looks for "
                "professional references and prefers at least one academic letter if "
                "you finished your studies within the last five years."
            ),
            sources=(
                (
                    "Brown’s programme-specific experience rule",
                    "https://sph.brown.edu/admission-aid/application-requirements",
                ),
                (
                    "Online MPH statement and references",
                    "https://onlinemph.sph.brown.edu/admissions",
                ),
            ),
        ),
        Programme(
            university="lund-university",
            anchor="lund",
            tracker_id="lund-vaphe-public-health-master-s-programme-master",
            name="Lund · Master’s Programme in Public Health",
            distinction="Explain how work outside healthcare served a population",
            rule=(
                "Lund requires a BA or BSc worth at least 180 credits and English 6 "
                "or English level 2. It considers academic preparation, professional "
                "experience and motivation. Work in another sector can demonstrate "
                "an interest in public health."
            ),
            action=(
                "Separate employment and volunteering on your CV. Employment "
                "certificates should identify the organisation, role, dates and "
                "duties. Answer all three statement questions within 800 words in "
                "total, excluding references. The last question asks about two "
                "global public health issues."
            ),
            sources=(
                (
                    "Lund entry and selection criteria",
                    "https://www.lunduniversity.lu.se/study/public-health-masters-programme-VAPHE",
                ),
                (
                    "CV, certificates and statement prompts",
                    "https://www.lunduniversity.lu.se/study/public-health-masters-programme-VAPHE/how-to-apply?tabs1=nav-apply-3",
                ),
            ),
        ),
        Programme(
            university="university-of-glasgow",
            anchor="glasgow",
            tracker_id="glasgow-public-health-mph",
            name="Glasgow · Master of Public Health",
            distinction="Check your academic background before choosing a specialism",
            rule=(
                "Glasgow asks for a UK 2:2 honours degree or equivalent with a "
                "social science, science or biomedical focus. Its examples include "
                "statistics, data science and public policy."
            ),
            action=(
                "Apply to the general MPH even if you plan to specialise in "
                "epidemiology or health economics. You can choose the specialism "
                "during induction week. Check the extra core course and the "
                "dissertation topic requirement before deciding."
            ),
            sources=(
                (
                    "Glasgow MPH backgrounds and specialisms",
                    "https://www.gla.ac.uk/postgraduate/taught/publichealth/",
                ),
            ),
        ),
    ),
    question="Can I add four months of volunteering to nine months in a housing job?",
    example=(
        "Suppose you analysed damp housing complaints for nine months after "
        "graduating. You also volunteered for four months as an undergraduate. "
        "Report the paid role and volunteering separately. Ask Brown whether the "
        "volunteer role qualifies before claiming a year of experience for the "
        "online MPH."
    ),
    takeaway=(
        "For Lund, describe who used your analysis and what decision it informed. A "
        "housing team using your results to prioritise inspections is a concrete "
        "example. Only claim an improvement in health if you measured it."
    ),
)


BIOMEDICAL_ENGINEERING = Comparison(
    slug="biomedical-engineering-masters-biology-maths",
    label="Biomedical engineering",
    title="Biomedical Engineering Master’s Entry Routes for Biology Graduates",
    description=(
        "Compare Glasgow, ETH Zurich and CUHK biomedical engineering routes. Check "
        "which maths, physics and technical experience to document with a biology "
        "degree."
    ),
    reviewed="2027-01-01",
    subjects=("biomedical-engineering",),
    introduction=(
        "A biology degree can put you on different admissions routes even when the "
        "programme titles match. Start with your mathematics and physics modules. At "
        "ETH Zurich the track you choose changes the maths and physics you need to "
        "document."
    ),
    programmes=(
        Programme(
            university="university-of-glasgow",
            anchor="glasgow",
            tracker_id="glasgow-biomedical-engineering-msc",
            name="Glasgow · Biomedical Engineering MSc",
            distinction="Check which maths rule applies to your degree",
            rule=(
                "Glasgow normally requires a UK 2:1 or equivalent in engineering, "
                "computing science, physical sciences or mathematics, with at least "
                "two credit-bearing maths or engineering maths modules at a passing "
                "average. It separately considers biology, medicine and life science "
                "degrees with substantial maths."
            ),
            action=(
                "For a biology degree, show the credits, results and content of each "
                "quantitative course. Ask how the department assesses the depth of "
                "your maths. Recent graduates of Glasgow’s own Biomedical "
                "Engineering BEng and MEng cannot take this MSc because of course "
                "overlap."
            ),
            sources=(
                (
                    "Glasgow maths and degree requirements",
                    "https://www.gla.ac.uk/postgraduate/taught/biomedical-engineering/",
                ),
            ),
        ),
        Programme(
            university="eth-zurich-swiss-federal-institute-of-technology",
            anchor="eth",
            tracker_id="eth-biomedical-engineering-msc",
            name="ETH Zurich · MSc Biomedical Engineering",
            distinction=(
                "Choose one track after comparing its physics and maths syllabus"
            ),
            rule=(
                "ETH accepts an application for only one track. Biology and medicine "
                "appear among the backgrounds for Molecular Bioengineering and "
                "Medical Physics. The appendix sets different Part 1 minimums in "
                "maths and physics combined. Molecular Bioengineering requires 10 "
                "credits and Medical Physics requires 22."
            ),
            action=(
                "Use Part 1 on page 4 to match topics as well as credits. Check Part "
                "2 separately for 80 credits of subject-specific knowledge. Reaching "
                "the Part 1 number alone leaves that second assessment open."
            ),
            sources=(
                (
                    "ETH track eligibility",
                    "https://master-biomed.ethz.ch/admission.html",
                ),
                (
                    "ETH requirements appendix (PDF, page 4)",
                    "https://ethz.ch/content/dam/ethz/common/docs/master-profile/englisch/ingenieurwissenschaften/MSc-Biomedical-Engineering-Appendix.pdf",
                ),
            ),
        ),
        Programme(
            university="the-chinese-university-of-hong-kong",
            anchor="cuhk",
            tracker_id="cuhk-biomedical-engineering-msc",
            name="CUHK · MSc in Biomedical Engineering",
            distinction=(
                "Decide whether to document a relevant degree or technical experience"
            ),
            rule=(
                "Alongside the Graduate School’s general requirements, CUHK normally "
                "looks for a relevant engineering, science or medical bachelor’s "
                "degree. It also considers first degrees in other fields with "
                "appropriate experience in biomedical engineering or science and "
                "technology."
            ),
            action=(
                "First check whether your degree qualifies as a relevant science "
                "degree. If you rely on experience, describe the technical task, "
                "what you personally did and how someone could verify it. A specific "
                "instrument you calibrated tells the reader more than a laboratory "
                "job title."
            ),
            sources=(
                (
                    "CUHK programme entry routes",
                    "https://www.gs.cuhk.edu.hk/programmes/engineering/msc-biomedical-engineering",
                ),
            ),
        ),
    ),
    question="I studied biology and took calculus and statistics. Is that enough?",
    example=(
        "Two course titles alone leave three questions open. Glasgow needs to assess "
        "how much mathematics your biology degree contained. ETH needs evidence of "
        "physics for the tracks above. CUHK must assess whether your science degree "
        "is relevant."
    ),
    takeaway=(
        "Make a list with one row per assessed topic and columns for the module, "
        "credits, grade and syllabus page. Mark any missing physics topics before "
        "you choose your ETH track."
    ),
)


MANAGEMENT = Comparison(
    slug="management-masters-business-background-and-experience",
    label="Management",
    title="Management Master’s Degrees for Business and Non-Business Graduates",
    description=(
        "Check how Cambridge, UCL, St Andrews and Birmingham assess prior business "
        "modules, time since graduation and evidence of internships for a management "
        "master’s."
    ),
    reviewed="2027-01-01",
    subjects=("management",),
    introduction=(
        "Read your degree title, module list and graduation date together. Two "
        "economics graduates may face different decisions if one took a sequence of "
        "business modules. The same internship can matter to UCL and fall outside "
        "Cambridge’s work experience calculation."
    ),
    programmes=(
        Programme(
            university="university-of-cambridge",
            anchor="cambridge",
            tracker_id="cambridge-management-mphil",
            name="Cambridge Judge · MPhil in Management",
            distinction="Count business modules and check two separate time limits",
            rule=(
                "Cambridge asks for a first-class degree or equivalent outside "
                "business or management. More than three honours-level modules in "
                "the listed business subjects can rule you out. The list includes "
                "accounting, finance, human resources, marketing, operations "
                "management, strategy and supply chain management."
            ),
            action=(
                "Check your graduation date first. The FAQ allows at most one year "
                "since your undergraduate degree. Work experience is optional. The "
                "application page asks for less than a year of work since graduation "
                "and excludes internships and vacation jobs from that calculation."
            ),
            sources=(
                (
                    "Cambridge academic and professional criteria",
                    "https://www.jbs.cam.ac.uk/masters-degrees/mphil-management/apply/",
                ),
                (
                    "Cambridge graduation rule",
                    "https://www.jbs.cam.ac.uk/masters-degrees/mphil-management/faqs/",
                ),
            ),
        ),
        Programme(
            university="ucl-university-college-london",
            anchor="ucl",
            tracker_id="ucl-management-msc",
            name="UCL · Management MSc",
            distinction="Document placements that support your pathway choice",
            rule=(
                "UCL accepts any subject with a UK 2:1 or equivalent. A strong "
                "accounting and finance background suits the Finance pathway. "
                "Corporate covers general management and can suit applicants with "
                "little previous study of accounting or finance."
            ),
            action=(
                "For a placement or non-degree course to count, obtain a letter on "
                "the organisation’s letterhead with the supervisor’s contact "
                "details. UCL considers up to five confirmation letters. The "
                "activity must fall within the two years before the MSc starts."
            ),
            sources=(
                (
                    "UCL pathways and confirmation letters",
                    "https://www.ucl.ac.uk/study/prospective-students/graduate/courses/management-msc",
                ),
            ),
        ),
        Programme(
            university="university-of-st-andrews",
            anchor="st-andrews",
            tracker_id="st-andrews-management-msc-msc",
            name="St Andrews · Management MSc",
            distinction="Prepare a statement for a change of field",
            rule=(
                "St Andrews requires a UK 2:1 honours degree or equivalent in a "
                "subject outside business or management. It directs business and "
                "management graduates towards options such as International Business "
                "and Marketing."
            ),
            action=(
                "Use the 500-word statement to explain your choice of programme, why "
                "management matters to you and why you chose St Andrews. Ask an "
                "academic referee for the original signed reference listed in the "
                "application documents."
            ),
            sources=(
                (
                    "St Andrews prerequisites and statement prompts",
                    "https://www.st-andrews.ac.uk/subjects/management/management-msc/",
                ),
            ),
        ),
        Programme(
            university="university-of-birmingham",
            anchor="birmingham",
            tracker_id="birmingham-msc-management",
            name="Birmingham · Management MSc",
            distinction="Check a route that accepts a business degree",
            rule=(
                "Birmingham accepts any subject. It lists a UK 2:1 honours degree or "
                "a postgraduate diploma, or an equivalent overseas qualification. It "
                "gives preference to applicants who exceed its minimum requirements."
            ),
            action=(
                "If you already studied management, pick a problem that your first "
                "degree left unresolved. Identify the part of the MSc that would "
                "help you address it. This gives you a specific reason for studying "
                "the subject again."
            ),
            sources=(
                (
                    "Birmingham accepted qualifications",
                    "https://www.birmingham.ac.uk/study/postgraduate/subjects/business-and-management-courses/management-msc",
                ),
            ),
        ),
    ),
    question="Do six months of internships extend Cambridge’s graduation limit?",
    example=(
        "Imagine you finished your degree 14 months ago, then spent six months as an "
        "intern and eight months in a permanent role. Cambridge excludes the "
        "internship when counting work experience. Fourteen months have still "
        "elapsed since graduation, which exceeds the FAQ’s limit."
    ),
    takeaway=(
        "For UCL, compare the placement dates with the intended course start. If the "
        "internship falls within the two-year period and supports your preferred "
        "pathway, request the confirmation letter while your supervisor is easy to "
        "reach."
    ),
)


COMPARISONS = (
    COMPUTER_SCIENCE,
    ARTIFICIAL_INTELLIGENCE,
    BUSINESS_ANALYTICS,
    FINANCE,
    ECONOMICS,
    MANAGEMENT,
    MECHANICAL_ENGINEERING,
    CIVIL_ENGINEERING,
    BIOMEDICAL_ENGINEERING,
    PUBLIC_HEALTH,
)
