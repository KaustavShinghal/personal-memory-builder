# Private intelligence companions

The builder uses a portable version of the offline readers and compilers. An empty review `{}` creates six files. These include experience and evolution discovery indexes, an advice history, an empty decision journal, a project focus directory, and a development profile. Discovery results are **unreviewed leads**. Each needs verification against the actual source. Reviewed cards need an owner-curated private JSON file. Keep the database, spec, output and any evidence excerpts private. Do not publish them as a template. No network calls are made by this compiler.

## Find and inspect evidence

Build an archive first. Search the local MCP for the topic or browse candidates, open the original conversations and check surrounding turns, dates, speaker, project, later corrections and any opt-outs. `chat_id` and `node` are the persistent database identifiers. Rendered source numbers apply to one answer only. This read-only SQL helps a local owner locate a known phrase and inspect its original turn. Replace the placeholder in your SQLite client. Keep the results private.

```sql
SELECT m.chat_id, m.node, m.role, m.created, m.text
FROM messages m JOIN chats c ON c.id=m.chat_id
JOIN history_registry h ON h.chat_id=m.chat_id
WHERE c.private=0 AND m.branch_position IS NOT NULL
  AND m.text LIKE '%' || :phrase || '%'
ORDER BY m.created;
```

Use exact excerpts from the original text, including punctuation. Each excerpt must occur exactly once within its message, so expand an ambiguous excerpt. The event dictionary allows a short local name to be reused across several reviews. The compiler derives offsets, message signatures and quote hashes itself. A user must separately check whether each quote actually supports its label. A literal match alone does not prove a causal or behavioral conclusion. Models or search can suggest candidates, but cannot confer owner review. Restricted, unavailable, undated, changed or ineligible evidence is rejected by the underlying readers. Avoid personal or sensitive information in review prose.

## Prepare and bind a private review

`examples/reviews.json` is a **synthetic** Harbor and Orchard example. Its `bindings` is deliberately `null`. Fill it only after inspecting the complete current archive and each card. Adapt event IDs, exact quotes, review dates and wording to your own archive. Do not copy synthetic claims into a real review. Each used event has `status: reviewed`. Each experience episode, decision case, focus project and development area has an explicit `review_status`. Active choices are `reviewed`, `approved`, `edited` and `revised`. These values record an owner decision after the underlying evidence has been checked. Comparison notes also need owner inspection.

For an experience episode, decision case or development area, set `review_status` to `paused`, `rejected` or `retired` when the owner wants to stop using its interpretation. Keep that decision and the old review privately. A new build omits the inactive card and its dependent comparison links. Sources used only by inactive cards are omitted from their reviewed indexes. Original eligible conversations remain independently searchable. To restore the interpretation, inspect the latest evidence and limits and record an approved revision in a new private spec. Changed or excluded event references in an active card cause the build to fail. Explicit `withdrawn` status requires removal of that reference and a new review of its dependents. For focus projects remove the withdrawn card and related connections from the next spec.

First run the following on the verified baseline. The queue is a private file that can contain precise excerpts.

```text
python -I -B -X utf8 builder.py queue --release <private>/r1 --owner <id> --out <private>/reviews/queue-01.json
python -I -B -X utf8 builder.py bindings --release <private>/r1 --owner <id>
```

Review the queue by platform, month and candidate type. It samples original eligible user excerpts, including a recent and, where possible, an earlier example from a different conversation family. Candidate excerpts must still exactly match their source. Each group has an unreviewed worksheet for the claim, scope, possible support, limiting evidence, alternative, current state and what would change the reading. Fill it privately with the owner after inspecting the surrounding passages across projects and dates. Empty fields represent unanswered questions. The queue covers screened candidates selected by the existing extraction rules. Use `get_development_profile(view="observations")`, `get_experience_history(view="candidates")` and `trace_advice(view="leads")` to investigate gaps, including quiet projects. A quiet archive cannot establish that a project failed.

Create a new private JSON document following the example. After human review, copy the **entire** output of `bindings` into its `bindings` property, including `archive`. Do not compute the hashes yourself. In the private config set `review_file` to the absolute path. Generate a new plan and build into a new release. A changed archive or grouping invalidates this binding. Reassess relevance and contrary evidence before accepting new signatures.

Then inspect and approve the completed spec, including the bindings, before running the build. A changed archive invalidates the bindings: inspect the new material and corrections before generating new ones. The signature is a change detector, not a trustworthy identity or proof of approval. `compile_profiles(db, Path(directory), spec)` requires the directory containing that database, writes six new files exclusively and refuses to overwrite an existing companion or journal. Build into a fresh private directory. Preserve existing journals and reviews rather than deleting them. The caller owns directory creation and database lifecycle.

The companion bindings now incorporate the verified builder owner and dated eligible original content, including later uncited turns. Previous pilot companion bindings do not match this revision. To update an existing private pilot installation, preserve the previous verified release and original review file, build a new baseline, inspect any new or changed evidence, obtain fresh bindings and build a new reviewed release. Previous unbound journal entries remain private historical records and require a newly owner-bound proposal before they can participate in the current predictions reader. The six companion filenames and CLI workflow remain the same.

The example shows decision stages, owner reports vs assistant recommendations, later correction, a project distinction linked to its evidence, and an independent Orchard episode. Its real print setback is the owner's report. The earlier rehearsal is not a real print success. The reader still requires checking originals and later turns.

## Additional review sections

All review sections are optional. See the synthetic example for the common event dictionary and populated experience, decisions and focus cards. Advanced structures below are the native compiler schemas with event references replaced by the common event keys.

* `experience`: `episodes` with `key`, `subject`, `terms`, `lesson`, `limit`, `test`, `reconsider`, `related` and `points` of `{event, kind, state}`. Optional `scope`, `reviewed` and `expires` specify transfer conditions and review validity; provide both dates together for a time-limited lesson. Optional `comparisons` connect distinct independently sourced episodes with `key`, `cases`, `question`, `reading`, `counterpoint`, `action`.
* `decisions`: `cases` contain `key`, `subject`, `scope`, `terms`, `finding`, `limit`, `next_check`, `change_course_if`, `choice`, `execution`, `result`, `assessment`, `reviewed` (ISO date), and chronological `events` of `{event, stage}`. Add `expires` for a decision interpretation that needs renewal. States are defined in `engine/decision_index.py` (`STATES`, `OWNER`, `ASSISTANT`). Result needs an owner observation. An assistant report is not an owner outcome. Optional comparisons require independent cases.
* `focus`: `projects` contain `key`, `name`, `question`, `test`, `reconsider`, `aliases`, `objectives`, `reviewed`, `expires`, `events` of `{event, stage}` and optional `distinctions` with `text`, one-based `refs` into that card's events and `topics`. `connections` can compare reviewed projects using `keys`, `shared`, `difference`. Both sections can use `exclude_chats`. Exclusions on advice also apply to focus.
* `evolution`: `events` maps common keys to `{kind}`. `tracks` have `key`, `type`, and `versions`. Each version needs `status`, `terms`, `subject`, `scope`, `interpretation`, `basis`, `alternative`, `when`, `experiment`, `reconsider`, `open`, `support` and `limits` (event keys), and `reviewed`/`expires` dates. Kinds, types, states and validation live in `engine/evolution_index.py`. Support needs two independent families on different dates. Limitations are mandatory. Append a dated `paused`, `rejected` or `retired` version to withhold a current interpretation without requiring new evidence for suspension. Reinstating or revising an active version needs later evidence and review. A time-scoped reader selects the latest version at that date before evaluating its support and expiry. It will not retrieve an older revision merely because the newer one is missing from a filtered view. `exclude_chats` is optional.
* `development`: `events` maps common event keys to `{kind, label?, note?}`. Each `areas` card has `review_status`, `key`, `subject`, `interpretation`, `caveat`, `why`, `experiment`, `reconsider`, `confidence`, `evidence` and `limits` (event keys). Include a list of search phrases in `terms` suitable for the owner's domain. Add `scope`, `reviewed` and `expires` for an applicable, time-limited interpretation. Provide both dates together. Three to seven grounded events must include a genuine limit and two independent supporting families spanning at least 30 days. The reader in `engine/development_profile.py` performs the final independence and eligibility check.

The journal starts empty. Use the offline journal command below to stage a new version. A proposed action is not permission or evidence of an attempt. Never replace an existing journal just to regenerate indexes.

`tests/test_reviews.py` demonstrates a synthetic SQLite archive, empty discovery, a fully populated reviewed example, stale/missing/withdrawn rejection, reader loading, and refusal to overwrite. The reader's conservative checks may reject material the owner considers relevant. Inspect the original and adjust only if the revised quote and interpretation are genuinely justified. Expired reviews and archive changes limit later use even after a successful compile.

## Working cards

For simple, recurring preferences create an additional private file and set `cards_file`. Use only a pattern the owner endorses. Each source must have a matching provisional ledger observation and unique wording across independent conversation families. The displayed observation may be shorter than the full message. Inspect it first with `search_working_memory`.

```json
{
  "signature": "<archive value from bindings>",
  "cards": [{
    "reviewed": true,
    "scope": "physical print jobs",
    "statement": "Check the proof before committing to a print run.",
    "evidence": [{"chat_id":"harbor","node":"h3"},{"chat_id":"orchard","node":"o1"}]
  }]
}
```

For subsequent corrections, remove stale cards during the next review rather than retaining them as timeless rules. A project map is a convenience for retrieval. It never grants permission to proceed.

## Optional supporting evidence

A separate `support_file` holds selected, reviewed artifact or delegated-work excerpts. Use `{"signature":"<archive>","records":[{"kind":"artifact","reviewed":true,"parent":"harbor","created":1736035200,"text":"The print preview used a test pattern."}]}` with real authorized replacements. Use `subagent` for a delegated report. The parent must be an included conversation, and `created` must be an epoch timestamp in seconds. The supporting search tool labels these results separately. Never promote them into the owner's own words.

## Optional prediction journal

To freeze a recommendation against an existing reviewed advice case, create a private JSON request, for example

```json
{
  "kind":"proposal", "key":"proof_check", "case":"harbor_print",
  "question":"Should we request a new proof?",
  "recommendation":"Ask for one physical proof first.",
  "prediction":"A new proof will catch a print mismatch before a large run.",
  "measure":"Count visible defects in the proof and in the final print.",
  "would_reverse":"The vendor can demonstrate a recent equivalent signed proof.",
  "when_to_check":"After the next sample.",
  "conditions":"Use the same printer, paper and production settings."
}
```

```text
python -I -B -X utf8 builder.py journal --release <private>/r2 --owner <id> --request <private>/proposal.json --out <private>/journal-01.json
```

The command stages a new journal outside the serving snapshot. Set `journal_file` to that path, re-inspect, rebuild into a new release, then check `trace_advice(view="predictions")`. Start each subsequent update from the latest accepted release to preserve its chain. For a later observation, use a newer authorized export, preserve the reviewed case anchor, import the earlier journal and then stage a request with `kind` (`choice`, `attempt`, `observation` or `feedback`), the same `key`, `value` from `engine/decision_journal.py`, `chat_id`, `node`, zero-based `start` and exclusive `end`, `same_scope:true` and `reviewed:true`. The owner statement must be later than the recorded proposal. A changed case or excluded source requires review. A local digest is an integrity check, not an independent timestamp.

When the proposal defines `conditions`, each later journal observation or action also needs an explicit `same_conditions:true` after the owner checks the original scope, comparable setting, and the actual evidence. A proposal alone does not create a choice or attempt. A recorded attempt does not establish success. The comparison remains unknown until an eligible owner observation follows the most recent attempt. A rehearsal, assistant-reported test or an earlier observation needs separate treatment.

## Rehearse an evolving profile

The pair [longitudinal-history.json](../examples/longitudinal-history.json) and [longitudinal-review.json](../examples/longitudinal-review.json) demonstrates both development and evolution. Copy these synthetic files outside the checkout for an exercise. Create a new synthetic owner with the history file as its only ChatGPT input and `shared` false. Build a baseline. Set the private review copy's `bindings` to the CLI output, set `review_file`, inspect again and build a new release. Query `get_development_profile` with `{"topic":"print"}` and then with `{"topic":"print","as_of":"2024-02-10"}`. The first view contains a qualified interpretation. The second withholds it because the small-run exception was recorded later. `{"view":"evolving","topic":"proofs","as_of":"2025-01-01"}` shows the tentative preference. With a 2031 cutoff its review has expired. The corresponding test also removes the qualifying chat and verifies that stale reviews cannot be reused.

## Coaching changes and synthetic checks

| Pilot behavior | Portable change | Regression check |
| --- | --- | --- |
| Development and experience had a message count stamp. Advice and evolution already hashed visible text. | Use owner-bound content stamps and verify the current original's role, visibility, date and exact range. No machine-specific identity setting or model service is required. | Same-count uncited edit, identity hold, and owner swap with unchanged synthetic conversations withhold reviewed companions. |
| Private queue sampled ledger records without reopening each excerpt. | Recheck the original and expose a review worksheet with uncertain fields. | Pipeline queue, excluded content and candidate import tests. |
| Active reviewed cases and retirement of evolving tracks. | Withhold inactive cards, comparison dependencies and expired reviews; active evolution revisions need new evidence. | Paused and revised pottery tracks, rejected drawing area, historical cutoff and filtered source checks. |
| Journal tracked proposal, user choice, attempt and observation. | Bind proposals to the owner and optionally freeze comparable conditions. Keep observations distinct from attempts. | Synthetic weaving proposal, unmatched conditions rejection, comparison after later qualifying observation. |

Run `python -I -B -X utf8 tests/test_coaching.py` to reproduce the additional fictional domains. The tests establish reader and offline compiler behavior on selected cases; the discovery cues still favor English wording, and the owner must assess whether the original excerpts establish the interpretation. Fresh assistant answer quality and coaching usefulness in real personal histories remain separate evaluations.
