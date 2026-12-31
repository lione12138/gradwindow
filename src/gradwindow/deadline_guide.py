"""Reading guide for the dates and evidence on public master's pages."""


def render_deadline_guide() -> str:
    return """<p>An application window is the period when a university accepts applications
for a particular intake. The opening date is the first day you can submit.
The deadline marks the cutoff for that round.</p>
<p>Two applicants to the same master's programme can have different deadlines.
Start with the year and term you want to begin studying, then check which round
accepts your application and what the university must receive by the cutoff.</p>
<section>
  <h2>Which round can I use?</h2>
  <p>The <strong>intake</strong> is when you start the degree. A <strong>round</strong>
  is a period when you can apply for that intake. Several rounds can lead to the same
  start date, and applications can open in the previous calendar year.</p>
  <p><a href="../../subjects/">Compare programmes by subject</a> or find the exact
  degree in the <a href="../../#application-board">application tracker</a>. Match the
  campus, study mode and applicant category on the university's page. If a later round
  lists only domestic applicants, an international applicant should look for the last
  round that explicitly accepts them.</p>
</section>
<section>
  <h2>Has the university confirmed this date?</h2>
  <p><strong>Verified official window.</strong> Open the linked source and check the
  intake and round against the university's latest instructions. The verification date
  tells you when GradWindow checked the information.</p>
  <p><strong>Deadline only.</strong> The university gives a closing date but we have
  no verified opening date for this round. Check the application portal for availability.
  These dates stay out of open counts and calendar downloads.</p>
  <p><strong>Official recurring policy.</strong> The university gives a repeating rule.
  GradWindow applies it to a calendar year. Check for exceptions for your intake.</p>
  <p><strong>Unofficial estimate.</strong> GradWindow projects a previous cycle forward.
  Use this date to set a reminder to check again. Wait for the university to confirm
  the current window before relying on it.</p>
</section>
<section>
  <h2>Does “before” include the date shown?</h2>
  <p><strong>Before a date</strong> excludes that day. Plan to finish on an earlier day.
  <strong>By a date</strong> means the stated cutoff is the latest you can submit.
  Check the exact time and time zone before converting it to your local time.
  If no time is given, ask admissions to confirm the cutoff.</p>
</section>
<section>
  <h2>What must arrive by the deadline?</h2>
  <p>Check whether the university requires a submitted form or a complete file.
  Look for separate deadlines for fee payment, references, transcripts and test scores.
  If the fee must clear by the cutoff, allow time for processing.</p>
  <p><a href="../masters-application-checklist/">Check when referees receive invitations
  and which transcript to upload</a>. For an example of how coursework affects
  eligibility, <a href="../data-science-masters-prerequisites/">compare three
  data science programmes</a>.</p>
  <p>A decision date tells you when to expect a result. An offer acceptance deadline
  tells you when to respond. Neither extends the time to submit your application.</p>
</section>
<section>
  <h2>What should I save or check again?</h2>
  <p>Use the <a href="../../calendar.html">application calendar</a> to compare dates.
  A university's calendar download includes open and upcoming verified windows and
  recurring policies. It leaves out estimates. For a “before” deadline, the all-day
  reminder falls on the preceding day. Recheck the official cutoff before submitting.</p>
  <p>If a date is missing or under review, find the university in
  <a href="../../sources.html">sources and coverage</a>. If its admissions page
  still leaves the timing unclear, ask which round accepts your applicant category,
  when the complete file is due and which time zone applies.</p>
</section>"""
