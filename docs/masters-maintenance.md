# Master's admissions maintenance

Run `python -m gradwindow.masters_maintenance --output tmp/masters-maintenance`
from the repository root with the package installed. The [update
workflow](../.github/workflows/update-data.yml) runs this on the checked-out
data before the daily refresh or push validation. Translation-only runs skip it.
The job summary includes coverage and up to ten urgent groups. The
`masters-maintenance-<run>-<attempt>` artifact retains the summary and full
JSON report for 14 days. The report never writes back to the review queue or
approves any record.

## Start with official notices

Read `noticeSearches` in the maintenance artifact before choosing an adapter to
edit. It ranks universities, entry cohorts and applicant categories by distinct
programme count. A single notice may answer many opening-date questions.
Investigate `deadlineChanges` and due follow-ups separately. Changes include a
new URL, an earlier or later closing day, or a change from inclusive to exclusive
submission. A changed observation cannot overwrite a reviewed deadline.

1. Find the university's official application notice. Confirm the exact intake,
   submission route, applicant categories, and any exceptions such as separate
   scholarship dates or a departmental portal. Keep an uncertain opening empty.
2. Use the membership hashes in the search result to locate the individual
   `openingGroups`. Check each programme against the source. The report keeps
   different rounds, deadlines, deadline semantics, source URLs and application
   URLs separate. A search result alone never authorizes a date.
3. After review, copy the exact `scope` objects into an entry in
   [shared-openings.json](../data/ops/shared-openings.json). Record the reviewer,
   UTC review day, official notice URL, intake, opening day, selector and full
   wording. For an explicit opening, match the complete paragraph with the
   named term and year. For a publication-based opening, confirm the dated
   publication, the full paragraph making the notice effective on publication,
   the title and the separate entry statement. Never derive a date from a URL.
4. Run `gradwindow discover-programmes --university KEY --dry-run` and check
   `adapterDiagnostics.sharedOpenings`. Review the count and exceptions, then
   run discovery and the ordinary window-candidate approvals. A notice can
   complete a known programme only. It cannot replace an inferred, recurring,
   or programme-specific opening. Existing exact windows and date changes use
   the same review and confirmation rules as other discoveries.

The programme list and evidence fingerprint bind each group to one review.
An edited notice, different programme list or changed document hash requires
another check. The workflow warns during collection. The next snapshot lists
the reason and updated group checklists under `openingChecks`. Matching published
windows move to review even if the adapter also reports a drop in coverage.
Do not copy a hash merely to clear a warning. Recheck the effective date,
programme set, intake and restrictions against the new material.

The Zhejiang example joins a dated notice with separate programme tables.
The Berkeley example is a narrower exception for one reviewed course. A
season-only listing stays blocked unless an explicit opening notice names the
term and year, the exact degree page still verifies the deadline and season,
and the reviewed programme and application links still match. Never extend
that decision to other courses sharing a closing date.

### Notices covering an entry year

For Birmingham the [admissions portal](https://admissions.bham.ac.uk/knowledgebase/article/KA-01352/en-us/?level=postgraduate)
announces two entry years together. The `entry-year` check binds the 2027
entry sentence to 1 October 2026. The [application guide](https://www.birmingham.ac.uk/study/postgraduate/taught/apply)
independently identifies September 2027, the submission deadlines and
exceptions. Compare each course with its own reviewed deadline and visa
wording. On 24 December 2026 the review covered 158 taught courses with
144 visa and 157 non-visa routes. It excluded mixed research listings,
ambiguous application channels and other intakes.

`courseGroups` shares only the common fields of a route. Its `sources` map
binds one programme page to one group fingerprint. A changed course needs
individual review. A changed opening paragraph or list of exemptions puts
all dependent routes back in review. When checking `routeHash`, compare
the ordered, whitespace-normalized sections matched by `routeSelector`.
Only the full notice and the course's own reviewed deadline excerpt are
copied into the candidate. Discovery still requires separate approval.

### Watching guidance without an exact day

Scheduled and manual data refreshes also run the following check. Push
validation and the default local report stay offline and list all searches.

```
python -m gradwindow.masters_maintenance --check-notices --output tmp/masters-maintenance
```

[Opening watches](../data/ops/opening-watches.json) record the official
sections checked, the reason an opening remains unknown and a recheck date.
Each page is fetched once per check. Read `openingWatches` for results and
`waitingForOpening` for group IDs temporarily omitted from `noticeSearches`.
The underlying `openingGroups` remain visible. A change in the reviewed
course set, a changed or unavailable paragraph, an ambiguous selector, or
a review due date restores the search and raises a workflow warning.
Unreviewed observations and the final seven days stay actionable. Existing
follow-ups and changed deadlines retain their separate queues.

To review a watch, check the individual courses and all relevant official
guidance. Compare the normalized text of each unique selector with
`watch_text` and the sorted fingerprints from `watch_scope` before recording
their respective `_digest` values. Set a new review date within 30 days.
A system switch date at Edinburgh, an open status at Bristol and general
application advice at Southampton provide no exact shared opening day.
Watches cannot create candidates, change a public date or trigger approval.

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
