"""Subject-specific prompts for reviewing application materials."""

PREPARATION: dict[str, tuple[str, str]] = {
    "advanced-computer-science": (
        "How can I show the depth of my computing coursework?",
        "Find an advanced module on your transcript and revisit its syllabus. Pick "
        "one assignment where you had to justify a design choice and explain how you "
        "evaluated the result.",
    ),
    "artificial-intelligence": (
        "Which model result is worth discussing in my statement?",
        "Choose a project where you compared a model with a simple baseline. Explain "
        "why you chose the evaluation measure and describe one type of error that a "
        "headline score could hide.",
    ),
    "bioinformatics": (
        "How can I show both biology and computing experience?",
        "Pair a biology module with an example of data analysis from your coursework. "
        "Describe the biological question in plain English, your role in the analysis "
        "and one limitation of the dataset.",
    ),
    "computer-science": (
        "How can I check whether my degree covers the computing basics?",
        "If a course lists prior study in programming or algorithms, find the "
        "matching module titles and credits on your transcript. Save syllabus "
        "descriptions for modules with broad names.",
    ),
    "cybersecurity": (
        "What can I share from a security project?",
        "Pick a classroom exercise or an approved example of defensive work. Describe "
        "the risk you assessed, one safeguard you recommended and how you "
        "communicated its effect, keeping sensitive system details private.",
    ),
    "data-science": (
        "How do I show what I did in a team data project?",
        "Choose one decision you made about missing data, sampling or validation. "
        "Explain how it affected the result and identify the specific analysis or "
        "code you contributed to the team.",
    ),
    "accounting": (
        "How can I match my accounting modules to the entry criteria?",
        "Compare any listed subjects with the topics in your course outlines. If one "
        "module covered both financial reporting and audit, note which assessments "
        "tested each area and where the credits appear.",
    ),
    "accounting-and-finance": (
        "What example connects financial reporting to a valuation?",
        "Revisit a company analysis from your coursework. Identify a figure you took "
        "from the accounts, explain an adjustment you made and describe how it "
        "changed your valuation assumptions.",
    ),
    "applied-economics": (
        "How do I explain an empirical project in a short statement?",
        "Start with the practical question you investigated. Name the outcome you "
        "measured and the comparison group you used, then explain one reason the "
        "result might differ in another setting.",
    ),
    "business-analytics": (
        "What decision did my analysis help someone make?",
        "Select a report or dashboard you helped build. Identify who used it, the "
        "decision they faced and one measure you chose to check whether the change "
        "had the intended effect.",
    ),
    "economics": (
        "How can I document the maths behind my economics degree?",
        "Use your module outlines to locate topics such as optimisation or "
        "probability if the course mentions them. Record where you studied each "
        "topic, the credits awarded and the relevant grade.",
    ),
    "economics-and-data-science": (
        "How can my code support an economic argument?",
        "Trace one result from a research question to a chart or table. Explain a "
        "data cleaning choice you made and how it affected the economic "
        "interpretation of your findings.",
    ),
    "finance": (
        "Which finance track fits the coursework I have taken?",
        "Read the module descriptions for the first term of each track. Compare their "
        "use of accounting, valuation and quantitative methods with your transcript, "
        "then choose a relevant assignment to discuss.",
    ),
    "financial-economics": (
        "What would show I can test a financial theory?",
        "Choose a paper or dissertation chapter where you examined a prediction about "
        "markets. Summarise the theory, the evidence you used and a competing "
        "explanation you considered.",
    ),
    "financial-technology": (
        "How can I explain the purpose of a fintech prototype?",
        "Describe one step in a payment or lending process that your prototype "
        "addressed. Outline the user problem, your technical contribution and how you "
        "checked whether the design made that step easier.",
    ),
    "human-resource-management": (
        "What evidence can I use from a workplace initiative?",
        "Select a training, recruitment or retention initiative you helped deliver. "
        "Use anonymised figures to describe what changed and explain how employee "
        "feedback influenced your next decision.",
    ),
    "international-business": (
        "Which example shows how I adapted to a different market?",
        "Choose a case involving two markets and identify a customer habit or "
        "distribution constraint that differed between them. Describe how you changed "
        "your recommendation and what informed it.",
    ),
    "management": (
        "How can I describe leadership without a management title?",
        "Think of a project where you coordinated people with different priorities. "
        "Describe the decision you helped the group reach, the task you took "
        "responsibility for and the outcome you observed.",
    ),
    "marketing": (
        "What should I highlight from a campaign or class brief?",
        "Name the audience you wanted to reach and the insight that shaped your "
        "message. Pick a measure tied to the campaign goal and explain what you "
        "learned from it.",
    ),
    "advanced-chemical-engineering": (
        "How can I show readiness for an advanced process module?",
        "Check the assumed knowledge in the module description. Find a process "
        "modelling or design assignment in your earlier studies and identify one "
        "assumption you questioned when interpreting the results.",
    ),
    "architecture": (
        "Which drawings best explain how my design developed?",
        "If a portfolio is requested, check its page and file limits first. Pair an "
        "early sketch with a later plan or section and label the design decision that "
        "connects them.",
    ),
    "biomedical-engineering": (
        "How can I explain who a device was designed for?",
        "Choose a design brief from your studies. Describe the intended users, one "
        "constraint they faced and how your team translated it into a design "
        "criterion you helped assess.",
    ),
    "chemical-engineering": (
        "How can I document my chemical engineering background?",
        "Compare the listed entry subjects with your transcript and course outlines. "
        "If a combined module covered transport phenomena and thermodynamics, note "
        "how much assessed work you completed in each.",
    ),
    "civil-engineering": (
        "How can I connect a design project to my chosen specialism?",
        "Select a site constraint from a structures, transport or water project. "
        "Explain one decision it shaped and identify the drawing, calculation or "
        "report section you produced.",
    ),
    "electrical-engineering": (
        "How do I show experience with both theory and hardware?",
        "Find a project where you compared an expected signal or circuit response "
        "with measurements. Describe the discrepancy you noticed and how you "
        "accounted for it in your report.",
    ),
    "industrial-design": (
        "Which prototype changes belong in my portfolio?",
        "If the course invites design work, choose two versions of the same object. "
        "Annotate the feature you changed, the user observation behind it and what "
        "you learned from the next version.",
    ),
    "landscape-architecture": (
        "How can I show a site changing over time?",
        "If you submit a portfolio, pair a site survey with a seasonal plan or "
        "sequence of drawings. Explain how a change in water, shade or public use "
        "informed your proposal.",
    ),
    "materials-engineering": (
        "How can I explain a material selection decision?",
        "Use a component from a design project to name two properties that mattered "
        "in service. Describe how you weighed performance, cost and availability when "
        "recommending a material.",
    ),
    "materials-science-and-engineering": (
        "How do I link a material’s structure to its performance?",
        "Look for a report that connects a structural observation to a measured "
        "property. Identify the evidence you interpreted and any uncertainty that "
        "limited the conclusion you could draw.",
    ),
    "mechanical-engineering": (
        "Which part of a mechanical design project should I discuss?",
        "Pick one component you worked on and describe its design constraints. "
        "Explain how a calculation, simulation or prototype review led you to revise "
        "a dimension or feature.",
    ),
    "applied-mathematics": (
        "How do I explain the choices behind a mathematical model?",
        "Take one problem you translated into equations. Describe the simplifying "
        "assumption that made the model tractable and the check you used to see where "
        "its predictions held up.",
    ),
    "biology": (
        "How can I make a broad biology degree relevant to this course?",
        "Identify a theme in the course description and trace it through two modules "
        "you took. Choose a field report or literature review that shows how your "
        "interest developed.",
    ),
    "biostatistics": (
        "How can I show that I understand study design?",
        "Use an example from a statistics assignment with a health dataset. Describe "
        "how participants were selected, which outcome you analysed and how missing "
        "observations affected your interpretation.",
    ),
    "biotechnology": (
        "What can I show from a biotechnology group assignment?",
        "Choose a proposal you helped assess for a potential application. Identify "
        "the intended use, one feasibility question you investigated and the evidence "
        "that informed your team’s recommendation.",
    ),
    "chemistry": (
        "How should I describe the practical side of my chemistry degree?",
        "If the course asks about practical experience, use your handbook to "
        "distinguish taught classes from laboratory credits. Identify a report where "
        "you interpreted measurements and discussed uncertainty.",
    ),
    "mathematics": (
        "How do I document experience with mathematical proofs?",
        "Look through analysis, algebra or geometry modules for assessed proof work. "
        "If module titles are unclear, save the relevant syllabus pages and note a "
        "theorem you learned to prove independently.",
    ),
    "physics": (
        "Which example shows how I dealt with uncertainty in physics?",
        "Choose a result from a project where the data differed from a theoretical "
        "prediction. Explain how you estimated the uncertainty and what the "
        "comparison allowed you to conclude.",
    ),
    "statistics": (
        "What makes a statistical analysis a useful writing sample?",
        "If a sample is invited, select a report where you explained why a method "
        "suited the data. Point to an assumption you checked and how the check "
        "affected your conclusions.",
    ),
    "biomedical-sciences": (
        "How can I show experience evaluating biomedical evidence?",
        "Find a review where you compared studies addressing the same question. "
        "Highlight how their populations or measures differed and explain how those "
        "differences affected the strength of your conclusion.",
    ),
    "neuroscience": (
        "How can I connect my previous degree to neuroscience?",
        "Choose a question about the brain or behaviour that arose in your earlier "
        "studies. Link it to a relevant course topic and identify a research skill "
        "you already bring.",
    ),
    "nursing": (
        "Which nursing route matches my professional background?",
        "Check whether the programme is for first qualification or for registered "
        "nurses. If it asks for registration or experience, verify the accepted "
        "documents and the date by which each is needed.",
    ),
    "pharmaceutical-sciences": (
        "Which parts of my degree fit the pharmaceutical sciences track?",
        "Read the options for your chosen track and identify where your chemistry, "
        "formulation or quantitative coursework overlaps. Choose one assessed report "
        "that demonstrates how you evaluated published evidence.",
    ),
    "public-health": (
        "How can I write about the impact of a public health project?",
        "Identify the population a project aimed to reach and the outcome you "
        "tracked. Use aggregate figures where available and explain who may have been "
        "missed by the evaluation.",
    ),
    "applied-psychology": (
        "How can I connect a psychological concept to a practical problem?",
        "Choose a class or placement example where a theory shaped your "
        "interpretation of behaviour. Explain what you observed, the alternative "
        "explanation you considered and how you protected personal information.",
    ),
    "international-relations": (
        "What could make a foreign policy essay a good writing sample?",
        "If the programme requests written work, choose a paper that weighs competing "
        "accounts of one event. Check that the reader can identify your argument and "
        "the primary sources supporting it.",
    ),
    "public-administration": (
        "How can I describe my contribution to a public service?",
        "Trace a service request from its first contact to a decision. Identify the "
        "part of the process you helped improve, the people you coordinated with and "
        "how you assessed progress.",
    ),
    "public-policy": (
        "Which policy brief shows how I weigh alternatives?",
        "Look for a brief where you compared at least two options for the same "
        "problem. Explain the criteria you used, who would be affected and which "
        "uncertainty mattered most.",
    ),
    "social-work": (
        "What details should I gather about my placement experience?",
        "If experience is part of the entry criteria, check which paid or voluntary "
        "roles qualify. Record dates, hours, supervision and responsibilities while "
        "keeping identifying details about service users private.",
    ),
    "sociology": (
        "How can I connect social theory to my own research?",
        "Choose a concept that shaped your research question. Describe how it guided "
        "your choice of interviews, survey data or texts and how the evidence changed "
        "your interpretation.",
    ),
    "archaeology": (
        "How can I show what I learned from an archaeological record?",
        "Choose a field school report, museum assignment or catalogue entry. Describe "
        "the context recorded for an object or site and explain how gaps in that "
        "record affected your interpretation.",
    ),
    "digital-humanities": (
        "How can I explain a digital project to a humanities reader?",
        "Start with the question you asked of a collection. Describe how a choice "
        "about transcription, tagging or metadata affected which patterns became "
        "visible and whose voices remained hard to find.",
    ),
    "education": (
        "What experience could anchor my education statement?",
        "Recall a learning difficulty you observed in a class, workshop or tutoring "
        "session. Describe the change you tried and the evidence you used to judge "
        "how learners responded.",
    ),
    "english-studies": (
        "Which passage would make a strong close reading sample?",
        "If written work is requested, choose an essay where a detail of language or "
        "form shapes your argument. Check that quotations are placed in context and "
        "linked to your interpretation.",
    ),
    "history": (
        "How can I show my ability to work with primary sources?",
        "Pick an essay that draws on an archive, newspaper or oral account. Explain "
        "who produced the source, the audience it addressed and how that context "
        "shaped your reading.",
    ),
    "linguistics": (
        "How do I show experience analysing language data?",
        "Select a small example from a phonetics, syntax or corpus assignment. "
        "Explain the pattern you observed, how you classified the examples and which "
        "exception challenged your first explanation.",
    ),
    "philosophy": (
        "How can I assess the argument in my writing sample?",
        "If the course asks for an essay, mark the central claim, the steps "
        "supporting it and the strongest objection. Check that your reply addresses "
        "the exact premise the objection challenges.",
    ),
    "tesol": (
        "Which parts of my English teaching experience should I document?",
        "Check whether your chosen route specifies classroom experience and how it "
        "counts supervised practice. Record learner age groups, teaching hours and "
        "one lesson you adapted after reviewing learner feedback.",
    ),
    "world-history": (
        "How can I justify the regions and periods in a comparative essay?",
        "Explain what connects the places you studied, such as trade or migration. "
        "Show how different source collections shaped the comparison and where uneven "
        "coverage limited your conclusions.",
    ),
}
