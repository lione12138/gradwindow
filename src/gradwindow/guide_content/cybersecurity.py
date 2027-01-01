"""Cybersecurity entry requirements and worked application example."""

from . import Comparison, Programme

CYBERSECURITY = Comparison(
    slug="cybersecurity-masters-computing-background",
    label="Cybersecurity",
    title="Cybersecurity Master’s Entry Requirements and IT Experience",
    description=(
        "Compare computing degree requirements at Glasgow, Manchester and Birmingham "
        "with PolyU’s route for graduates who have relevant IT work experience."
    ),
    reviewed="2027-01-01",
    subjects=("cybersecurity",),
    introduction=(
        "Your job history, the title of your degree and the courses on your "
        "transcript answer different admissions questions. If you moved into IT "
        "after studying another subject, start with the programmes that explicitly "
        "consider that combination."
    ),
    programmes=(
        Programme(
            university="the-hong-kong-polytechnic-university",
            anchor="polyu",
            tracker_id="polyu-cybersecurity-msc",
            name="PolyU · MSc in Cybersecurity",
            distinction="Check the experience route for graduates of other subjects",
            rule=(
                "PolyU lists computing, computer science, engineering, information "
                "systems, mathematics and related disciplines. It also considers "
                "applicants from other fields who have a bachelor’s degree and at "
                "least three years of relevant IT work experience."
            ),
            action=(
                "For each role, note the dates, the time spent on IT "
                "responsibilities and an example of a decision you owned. If a job "
                "combined technical support with administration, explain the split. "
                "Ask how the department would assess that role before counting the "
                "entire period."
            ),
            sources=(
                (
                    "PolyU academic and experience routes",
                    "https://www.polyu.edu.hk/study/pg/tpg/2027/61039-fcy-pcy",
                ),
            ),
        ),
        Programme(
            university="university-of-glasgow",
            anchor="glasgow",
            tracker_id="glasgow-cybersecurity-msc",
            name="Glasgow · Cybersecurity MSc",
            distinction="Count computing and advanced programming modules",
            rule=(
                "Glasgow normally looks for a UK 2:1 or equivalent with computing as "
                "a major subject. At least 50% of credit-bearing modules should be "
                "in computing or advanced programming, with a passing average. The "
                "department may consider a 2:2 with a 2:1 average in accepted "
                "modules."
            ),
            action=(
                "Compare each transcript entry with the university’s list. It "
                "includes object-oriented programming, distributed systems and "
                "database subjects. If one course covers several listed topics, keep "
                "it as one module in your count."
            ),
            sources=(
                (
                    "Glasgow accepted modules and grade criteria",
                    "https://www.gla.ac.uk/postgraduate/taught/cybersecurity/",
                ),
            ),
        ),
        Programme(
            university="the-university-of-manchester",
            anchor="manchester",
            tracker_id="manchester-msc-cyber-security",
            name="Manchester · MSc Cyber Security",
            distinction="Check the computer science content of the degree",
            rule=(
                "Manchester describes successful applicants as typically holding a "
                "first-class UK computer science degree or overseas equivalent with "
                "at least 50% computer science content. It looks for strong "
                "programming and software development skills."
            ),
            action=(
                "Keep the credit weight of each computing course beside its title. "
                "If your final project carried twice as much weight as a taught "
                "module, a simple module count can give a misleading picture. Check "
                "the university’s equivalence guidance for your qualification."
            ),
            sources=(
                (
                    "Manchester academic background and qualifications",
                    "https://www.manchester.ac.uk/study/masters/courses/list/21575/msc-cyber-security/",
                ),
            ),
        ),
        Programme(
            university="university-of-birmingham",
            anchor="birmingham",
            tracker_id="birmingham-cyber-security-msc",
            name="Birmingham · Cyber Security MSc",
            distinction="Show where you learned programming and algorithms",
            rule=(
                "Birmingham asks for a UK 2:1 honours degree or international "
                "equivalent in computer science or a closely related subject. It "
                "describes programming ability and knowledge of data structures and "
                "algorithms as strong assets."
            ),
            action=(
                "Choose an assessed project and identify the programming course "
                "behind it. A brief account of why you selected a particular data "
                "structure can help explain a module with a broad title. Confirm "
                "that the department considers your degree related."
            ),
            sources=(
                (
                    "Birmingham degree and preparation guidance",
                    "https://www.birmingham.ac.uk/study/postgraduate/subjects/computer-science-and-data-science-courses/cyber-security-msc",
                ),
            ),
        ),
    ),
    question="Can three years in IT make up for an unrelated degree?",
    example=(
        "Suppose you studied history, then spent three years in IT support. PolyU "
        "gives you an explicit route to check. Glasgow still asks about your major "
        "and the mix of modules on your transcript. Manchester describes the "
        "computer science content of your degree."
    ),
    takeaway=(
        "Start with a dated employment history for PolyU. For a department that "
        "specifies a related degree, send the exact qualification and relevant "
        "coursework with your question. A technical job title alone cannot establish "
        "what your undergraduate degree covered."
    ),
)
