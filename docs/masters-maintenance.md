# Master's admissions maintenance

Run `python -m gradwindow.masters_maintenance --output tmp/masters-maintenance`
from the repository root with the package installed. The [update
workflow](../.github/workflows/update-data.yml) runs this on the checked-out
data before the daily refresh or push validation. Translation-only runs skip it.
The job summary includes coverage and up to ten urgent groups. The
`masters-maintenance-<run>-<attempt>` artifact retains the summary and full
JSON report for 14 days. The report never writes back to the review queue or
approves any record.

## Recovering a failed schedule

After a successful push validation on the latest main commit, the update job
can request one normal full refresh if the last published full check is over
48 hours old and the latest scheduled update failed. A pending dispatch or
any dispatch since that scheduled run suppresses the retry. The shared
concurrency group serializes these checks and refreshes. A dispatched run
cannot request another retry. Normal publication tests and evidence rules
still apply. Confirm the resulting monitoring timestamp on the live site.

## What to check first

1. Check the last successful full refresh. Sources can be checked independently
   while publication is stuck. A missing or invalid timestamp or a gap over 48
   hours emits an Actions warning. Check the last scheduled run, publication
   tests and merge result. A successful run still has to reach the live site.
2. Compare adapter health with unexpired official windows. The latter use
   the same trust audit and date rules as the board. This includes programme,
   group and university scopes across the master's directory. A school with
   one window counts once regardless of programme count. Only full windows
   can count as open. Reviewed deadlines are counted separately, with schools
   deduplicated in the combined total. Estimates and recurring dates are
   excluded. The JSON includes exclusions by reason and the IDs of healthy
   schools lacking usable full dates.
3. Review the first entries of `maintenance.json` under `reviewGroups`.
   Each source change groups pending or investigating queue items by URL and
   the observed hash prefix stored in the queue ID. Different versions remain
   separate. Unversioned changes stay separate. Errors group by URL and reason.
   Follow `recordIds` back to the published applications, then check the
   official page and evidence for each applicable intake and applicant category.
   `reviewIds` preserve the original work items.
4. Groups are ordered by the soonest remaining submission day, then the number
   of affected unexpired records. A deadline of "before 1 May" puts 30 April
   on the review calendar. The urgent group includes today through seven days
   ahead, UTC. Unresolved groups include sources without a mapped deadline.
   Expired groups sort last. A priority label never certifies a date.

All metrics describe the checkout before the run. The summary can therefore
remain available even if refreshed data subsequently fails its publication
checks. Reporting failures do not bypass those checks.

## Partial facts and programme guidance

The artifact also includes `deadlineReview`, a shortlist from the checked-in
candidate observations. Follow [the review procedure](reviewed-deadlines.md)
before publishing any row. The queue may contain several rounds per programme.

`blockedIntakes` keeps observations whose intake has no year or whose deadline
falls after a stated intake month out of that shortlist. Check the source
and refresh the candidate before approval. The command-line list retains the
original observation with a `reviewBlocker` explanation.

`guidanceDue` lists expired policies and those due within seven days. Check each
official source and its exact programme and intake before updating
`data/programme-guidance.json`. A programme may have one current guidance item.
Only explicitly listed IDs inherit a policy. An observation of open status is
limited to one programme for at most seven days after the check. The browser
also filters cached guidance dates. Neither guidance nor a reviewed deadline
produces a complete application window.

## Reviewing a programme with several official sources

Check intake, eligibility and submission dates together. The following cases
were reviewed on 24 December 2026.

- Berkeley's Graduate Division directory often names a season without an
  entry year. Confirm the actual cycle and portal before using the university
  opening date. Haas programmes have separate schedules. MBA/MEng applicants
  can use only the first two full-time MBA rounds. The summer MPA has an
  earlier cutoff for applicants needing F-1 or J-1 visas. The three public
  health supplemental deadlines depend on available places.
- Georgia Tech's portal may give a later administrative cutoff. Follow the
  admissions table linked to the correct degree and campus. A Fall MBA round
  does not establish a Spring deadline. Confirm who can use each date and
  whether the programme sponsors visas.
- When the portal and school disagree, keep the observation in review.
  A short-lived `conflicting-sources` entry in `data/programme-guidance.json`
  can show both official links in the catalogue. Supply excerpts from both
  pages, the exact programme portal and a review period of at most seven
  days. This guidance has no date fields for calendar export, reminders or
  open-window counts.
