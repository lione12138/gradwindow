# Master's admissions maintenance

Run `python -m gradwindow.masters_maintenance --output tmp/masters-maintenance`
from the repository root with the package installed. The [update
workflow](../.github/workflows/update-data.yml) runs this on the checked-out
data before the daily refresh or push validation. Translation-only runs skip it.
The job summary includes coverage and up to ten urgent groups. The
`masters-maintenance-<run>-<attempt>` artifact retains the summary and full
JSON report for 14 days. The report never writes back to the review queue or
approves any record.

## Daily source review

The daily pipeline and the monitoring publication job both reconcile the
monitor results. Run `python -m gradwindow.review_cycle` to repeat this locally
after monitoring. One pass processes every independent event. A second pass
over the same observations on the same UTC date leaves the queue unchanged.
The job never promotes deadlines or publishes changes from a review receipt.

- `data/ops/review-history.json` records original event IDs and detection times.
  Each expired group includes the source, record fingerprint and last submission
  day. A one-day buffer protects local cutoffs. Expiry says nothing about the
  accuracy of last year's dates or their applicability to a future cycle.
- A reviewed event matches only its observed URL, current configured source,
  original event ID, observation fingerprint and review time. Keep the reason,
  evidence links, reviewer, check time and next check with each receipt.
  A later event or a different observation needs fresh review. An investigation
  stays open. A successful read can settle a transport failure, never a date conflict.
- `review-queue.json` retains pending versions. Use `reviewWorkload` and
  `followUps` in the maintenance report to distinguish unscreened work from
  holds or missing evidence. Use `reviewBatches` to visit a shared source once.
  A due date requests another check. It never releases a hold automatically.
- `forecastWatches` tracks changes and access failures affecting live estimates,
  including those based on expired records. Recheck changed sources and transport
  errors after two days, blocks and HTTP failures after seven. Due checks and
  scheduled holds for the same official URL share up to a quarter of the existing rotation budget. The rest
  proceeds oldest first. The monitor stores the requested and final URLs for
  redirects so the same pages cannot consume every day's fresh-source slots.

## Check excluded windows and expiring evidence

Read both QS top 200 projections in `maintenance.json`. The 95% date target
uses `qsTop200Coverage.outlook`. Compare today's trusted full-period count
to `qsTop200Coverage.currentFullWindowTarget` (90%). The 85% 30-day floor uses
`qsTop200Coverage.fullWindowOutlook` and counts only trusted opening and
closing pairs. For each measure a school drops out the day after its last
valid submission day. A later deadline alone can preserve the first measure.
Check `fullWindowOutlook.firstDayBelowCurrentTarget` for the first day
below 90%, even when the 30-day floor is safe. `additionalSchoolsNeededNow`
measures today's gap and `additionalSchoolsNeeded` measures the 30-day gap.
`minimumDurableAdditions` takes the larger gap because a newly covered school
with a full period through the horizon improves both counts. Review
`fullWindowsExpiringWithin30Days` to identify schools at risk.
The projections assume no new records or changes to the evidence.

To revisit an exact opening quoted on a reviewed deadline, put its deadline
ID and proposed ISO opening date in `data/ops/opening-date-rechecks.json`.
If the primary document is inaccessible, use an object such as
`{"opensAt":"2027-04-06","evidenceIndex":1}` to check the second entry
in that same deadline's reviewed evidence list. The entry must have an
excerpt and an official university URL. A proposal cannot supply a URL.
The read-only **Verify proposed opening dates** workflow runs when this file
changes and accepts manual runs. The same check runs locally with
`python -m gradwindow.opening_rechecks --output tmp/opening-rechecks.json`.
Only existing, unexpired university deadline URLs are used. Replaced deadlines
drop out. Each receipt includes the checked URL, page status and an excerpt
for review. Even a matching pair needs a manual check of intake, applicant
eligibility, round and any earlier restrictions before approval. The job
does not write to published data, candidates or source state.

Use `qsTop200Coverage.openingReviewPriorities` to find schools where a
reviewed deadline would still be usable at the end of the 30 days. Schools
about to lose their last full period appear first, ordered by their last
submission day. Schools with only deadlines follow, ordered by the number
of dates still usable on that day. A deadline on the horizon counts if
submission is allowed that day. This list does not establish an opening
date or authorize promotion.

For expiring schools, start with `qsTop200Coverage.expiringSchoolSources`.
The list groups still-usable deadline IDs by school and page so a reviewer
can check each page once. Confirm the intake, route and exact opening
separately for every ID. An announcement that applications are already
open cannot establish the first day.

Use the individual programme's observations when checking a reviewed
schedule. A school's `needs-opening-date` status can come from another
course. A schedule for a course with no dates requires a successful
catalogue, a matching title, `no-deadline`, zero recorded windows, no
matching window in the catalogue, and an explicit `reviewedPartialCatalogue`
decision. Retain both exact dates in the reviewed evidence and the URLs of
each official source. Check the school calendar's term and eligibility
against the programme before recording a shared opening. A change to the
programme, monitor or observation requires a fresh check.

For a university that labels several intakes in the same year as numbered
sessions, include the official start month in the intake label when
available. Use the same label on the corresponding reviewed deadline so
the board displays the complete period once.

Start with `trustReviewBatches` in the daily report. Visit a source once
for exclusions with the same school, source, status, reason and recheck date.
Each batch retains the individual record IDs and review URLs. Use
`trustFollowUps` for the corresponding unexpired exclusions, even if the
source produced no new alert.

After checking both observations, a reviewer can link a hold to an approved
window or reviewed deadline in `data/ops/window-reviews.json`. Set
`replacement` to the target's `id`, `kind` (`window` or `deadline-only`) and
`fingerprint` from `observation_fingerprint`. Check any correction to the
programme, intake or applicant group explicitly. The two records must agree
on school, round, closing date and deadline semantics. The original remains
excluded. A deadline alone never supplies an opening date.

`reviewedReplacements` lists working links separately. A changed observation,
a failed window monitor or a flagged deadline check brings an unexpired
exclusion back for review. Other holds stay on their existing schedule.
This grouping leaves source alerts and their history intact.
Use `sourceChecksDue` for corroborating evidence expiring within seven days.
The dated [review ledger](../data/ops/window-trust-review-2026-12-26.json)
links each original observation to its decision and any replacement IDs.
It records historical decisions and has no authority to release a window.

The source monitor keeps its actual HTTP result. For UCL, a generic 403
can coexist with a recent exact course capture or a reviewed course panel.
Recheck identity, intake, applicant category, both dates and the application
route. The detail queue starts prioritizing these pages after seven days,
reserving about a third of its existing budget and respecting backoff.
Consecutive 403 responses preserve the original check time. An intervening
conflict or removal disqualifies older evidence.

Store reviewed evidence in `data/ops/window-source-checks.json` only after
reading the official pages. Bind each observation with
`window_reviews.observation_fingerprint`. Record the reviewer and the actual
UTC check time. Course panels need their named intake and dates per category.
For catalogue gaps, include the programme title, supporting excerpts and
URLs, the reason, and the complete source monitor content hash. Check each
supporting page again when renewing the evidence. A stale receipt, a search
snippet, a failed request or a retained baseline cannot renew a date.
Receipts expire after 30 days. If the dates or scope have changed, review a
new candidate instead. Existing holds and conflicting windows still apply.

When the central table omits the cycle year, confirm the full dates and
intake independently on the official department site. A previously approved
window can retain this evidence if the incomplete catalogue has exactly one
matching `inferred-cycle-year` row for the programme. Save the entire keyed
row in `reviewedCatalogueRows`. Its scope, cycle, round, audience, dates and
deadline semantics must agree. A changed row or source requires a new review.
Yearless catalogue entries alone cannot establish a window.

## Check evidence gaps before changing a parser

In `maintenance.json`, `deadlineEvidence.byUniversity` counts future closing
dates without an opening from pending known-programme guidance. It covers
window-specific evidence and older observations that lack full-text proof.
`deadlineEvidence.observations` lists the original scopes before deduplication
and before removing reviewed dates. These counts are neither publishable
windows nor the size of the review queue.

- For `general-calendar`, check the programme, applicant and semester on the
  course page. For `relative-year`, `missing-year`, `academic-year-only` or
  `intake-unconfirmed`, find a source that explicitly names the cycle and term.
- For `scope-unconfirmed`, check the portal, mode, applicant category and
  exceptions. For `not-in-catalogue` or `not-reobserved`, check the current
  directory before trying to recover an old date.
- For `missing-evidence`, capture the actual official page on a successful
  refresh. Keep blocked sources pending. Avoid adding a blanket quality label.
- For `official-full-text`, use the ordinary review queue. Check the quote,
  restrictions and application route before approval. One programme can have
  several rounds with different evidence. An explicit opening does not make
  a general or yearless closing date eligible.

Adapters can attach a `DeadlineObservation` to each window. Keep the literal
date token and its surrounding text, including the intake, from the same
official source. Discovery binds them to the programme, URLs, applicant
categories, round and dates. A change invalidates the old review. A later
successful scan that no longer observes a retained passage marks it stale.
The public deadline-only list can show a time for an unambiguous reviewed
cutoff, including noon GMT+8 and supported January or February US time zones.
Keep ambiguous dates at day precision. This does not supply an opening.
Use the optional `restriction` field for programme-specific eligibility, mode
and route limitations. Provide both languages and the official quote and URL.

An overview with a month and day alone cannot establish the intake. Preserve
its `missing-year` observation. For an independent review, verify the exact
date on a programme page and the entry cohort on official sources, then cite
the original catalogue passage alongside those sources. A unique matching
review is reported as `reviewedId` with its verified `reviewedIntake`.
An `academic-year-only` observation can link to a review for that same
academic year without assigning an entry month. Both kinds stay outside the
approval queue. Use `observationId` to record a dated follow-up on unresolved
evidence. After a refresh, check that the passage and scope still match.

## Review programme rules separately from dates

The `courseRules` entries in [programme-guidance.json](../data/programme-guidance.json)
record a decision for each still-relevant intake and applicant group at review
time. Always use the programme page for that intake. Compare its application
instructions with the general schedule, check the applicant tab, campus, degree
and any earlier exceptions, then record the supporting excerpt and both
languages. Keep records with unknown scope on hold.

- `guidance` covers a confirmed general rule. `exception` uses the course's
  own instructions. Both appear only in the programme catalogue.
- `not-offered` excludes a particular semester and audience. `check-source`
  preserves an unresolved observation. `separate-deadline` flags a general
  date superseded by independently reviewed round-specific dates.
- Use `course_policy.policy_scope(window)` for each decision key and
  `course_policy.policy_key(candidate)` to pin the full reviewed set. Only
  renew the fingerprint after checking every affected source. The maximum
  review period is 31 days. Discovery never renews a review.

Changes to the intake flags, source passages, exception wording or route set
suspend the affected programme's advice. The maintenance report retains the
original source classification, adds `policyDecision` to matched observations
and lists changed, missing, expired and soon-due checks in `courseRulesDue`.
Rules cannot create a dated record, trigger calendar export or increase open
counts. Independently reviewed exact dates keep their own evidence.

The [catalogue review log](../data/ops/catalogue-reviews.json) distinguishes
redirects, confirmed replacement codes, removed options and unresolved listings.
Only a verified code replacement suppresses a projection for the named year.
Directory redirects never copy dates between course IDs. Check
`catalogueReviewsDue` before renewing or retiring these decisions.

## Start with official notices

For a programme with one portal deadline and an official table of rounds,
use `round-table` only after checking the entry term, audience, programme ID,
application form and the corresponding named round. Pin the normalized table
hash and both date strings. A changed table or portal scope requires review.
Do not extend the opening to any other round or course.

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
   the title and the separate entry statement. For a `timeline` rule, check
   the unique fall intake heading and immediately following table, including
   its headings, every row, the opening day and the term start. Pin the
   normalized rows in `tableHash` and each independently verified course in
   `courseGroups`. A change to the table requires checking the shared notice
   again. A course change affects its own scope. Never derive a date from a URL.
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

Save the sorted list from `watch_scope` in `reviewedMembershipHashes` alongside
its `groupsHash`. On a scope change, `openingWatches[].scopeChanges` lists
the new or changed group hashes, their programme IDs and the prior hashes
that no longer match. Compare the latter with the previous report to find
removed groups. This diagnostic appears only if the saved list matches the
reviewed digest. The whole watch still returns to review on any mismatch.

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
3. Start with `reviewBatches` in `maintenance.json`. Each entry's
   `groupIndexes` are zero-based positions in the same report's `reviewGroups`.
   Read the page once for multiple versions only when the URL, university and
   complete set of known application IDs match. Use each version's own hash
   and evidence to decide each item. Batch membership never clears a change,
   extends a review, or identifies the latest version. Indexes are valid
   only within one snapshot. Errors and incomplete matches stay separate.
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

Check intake, eligibility and submission dates together. When an official
candidate matches a published programme and both dates but disagrees on the
intake, batch promotion stops for that candidate. Verify both calendars,
intake, route, round, mode and applicant group on the official pages. For a
one-to-one correction run `gradwindow approve-adapter-windows --reviewer NAME
--intake-corrections FILE`. The JSON file must contain a nonempty `pairs`
array. Each entry includes the candidate ID in `candidateId`, the complete
previous application in `previous`, the candidate record in `observed` and
the reviewed `evidenceExcerpt`. Stale pairs, duplicate targets, incomplete
opening evidence and changes to dates or programme scope fail the entire
batch. A correction retains the published ID for reminders and saved entries.
Never infer an intake from the year embedded in a record ID.

`data/ops/window-reviews.json` binds exceptions to the reviewed observation.
A hold keeps the old record for audit and excludes it from trusted results
and forecasts. A no-prediction decision suppresses only that projection.
Prerequisites are shown only on the matching official record. The maintenance
report lists due checks in `windowReviewsDue`. A review date never clears
a hold automatically. When evidence changes, review the new observation.
The source review receipt for 25 December 2026 groups resolved alerts by
URL and original hash prefix. Its record IDs reconstruct the exact alert IDs.
Other versions and unresolved cases remain in the queue.

The following cases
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
