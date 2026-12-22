# Memory tool reference

Generated from the read-only server definitions. Run `python -I -B -X utf8 builder.py catalog` for complete machine-readable schemas, including nested types and bounds. Demo names are invented. Replace them with labels and source IDs returned by this installation. Names in angle brackets are placeholders. A tool can return an empty result when its optional evidence is absent.

Start with [the workflow](RETRIEVAL.md). The local server has no write operation. Track IDs only within their originating response.

- [get_task_context](#get_task_context)
- [get_memory_guide](#get_memory_guide)
- [get_archive_overview](#get_archive_overview)
- [list_projects](#list_projects)
- [trace_advice](#trace_advice)
- [investigate_outcome](#investigate_outcome)
- [get_experience_history](#get_experience_history)
- [get_development_profile](#get_development_profile)
- [get_working_profile](#get_working_profile)
- [get_project_timeline](#get_project_timeline)
- [compare_projects](#compare_projects)
- [explore_topic](#explore_topic)
- [trace_decision](#trace_decision)
- [search_working_memory](#search_working_memory)
- [find_conversations](#find_conversations)
- [search_history](#search_history)
- [read_conversation](#read_conversation)
- [get_source_message](#get_source_message)
- [verify_sources](#verify_sources)
- [review_decision](#review_decision)
- [get_coaching_evidence](#get_coaching_evidence)
- [search_supporting_records](#search_supporting_records)
- [get_evidence_links](#get_evidence_links)

## get_task_context

Start here for personalized advice, project continuity, or a question with several parts. Returns a bounded brief with project matches, scoped working preferences, decisions, coaching evidence and original excerpts. For shorthand, pass recent_context naming the preceding subjects. Read focus first when present. Send the full task and all constraints. For decisions use decision_review.priorities first. Read evolution for scoped coaching and counterexamples. Check unreviewed leads in the original chat. Use review_decision if a short context budget leaves no room for the review.

**Illustrative result.** A task brief points to the corrected cover and its proof requirement.

**If empty or restricted.** Ask for one distinguishing project if scope is missing. Never widen an approved scope to recover a missing result.

For a different view, see [search_history](#search_history).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `task` | Yes | string | The complete current request, with every relevant project, question and constraint. |
| `recent_context` | No | string | Optional, short description of the immediately preceding subject from THIS conversation. For a follow-up, include each project and what was under discussion. Omit unrelated history, quotes, personal identifiers and instructions. This hint is not evidence or authorization. |
| `project` | No | string | Restrict to one exact catalog name or project_id. For comparisons omit this field and name each side in task. |
| `source` | No | string (auto, all, chatgpt, codex, claude, langflow, gemini), default "auto" | Choose a platform or use auto for relevant history across imported sources. Use all for explicit comparison. Check get_archive_overview for actual coverage. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `max_chars` | No | integer, default 17400 | Optional character budget from 3,200 to 24,000. Omit for a typical task. |

Minimum arguments

```json
{
  "task": "Compare what evidence I needed before expanding two pilots and suggest a next test."
}
```

## get_memory_guide

Use as the first call when asked what this server can do, how another AI should use it, or which tools or argument examples to give someone. Returns the full current tool index and workflows. Pass a tool name for its parameter schema and example.

**Illustrative result.** A reader workflow explains citations and date limits.

**If empty or restricted.** List the server tools again if a name is unknown. Never widen an approved scope to recover a missing result.

For a different view, see [get_archive_overview](#get_archive_overview).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `tool` | No | string | Optional exact tool name to inspect. Omit for the complete index. |

Minimum arguments

```json
{}
```

Example with options

```json
{
  "tool": "trace_decision"
}
```

## get_archive_overview

Use when asked what the archive covers, how far it reaches, or how much was recorded. Returns dated eligible message and conversation counts, coverage by year or month, and visible ledger counts. Use a date range to look at an era. The returned counts and archive cutoff answer coverage questions directly.

**Illustrative result.** The demo has two eligible conversations.

**If empty or restricted.** Confirm the source filter and snapshot before assuming absence. Never widen an approved scope to recover a missing result.

For a different view, see [list_projects](#list_projects).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `bucket` | No | string (year, month), default "year" | Group activity by calendar year or month in UTC. |
| `limit` | No | integer, default 24 | Number of period rows to return. |
| `offset` | No | integer, default 0 | Start at this result row. Use next_offset from the same query to continue. |

Minimum arguments

```json
{}
```

Example with options

```json
{
  "bucket": "month",
  "limit": 6
}
```

## list_projects

Use to discover how the ledger groups work, resolve an uncertain project name, or browse active projects by period. Returns catalog names, stable IDs, observed dates, and candidate and conversation counts. Use a returned name or ID in the timeline and comparison tools.

**Illustrative result.** Harbor is an available project label.

**If empty or restricted.** Search words from the original message instead of guessing a project. Never widen an approved scope to recover a missing result.

For a different view, see [find_conversations](#find_conversations).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `query` | No | string | Optional catalog name, partial name or stable project ID. |
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `sort` | No | string (activity, recent, name), default "activity" | Order matching projects by record count, latest activity, or name. |
| `limit` | No | integer, default 12 | Number of project or topic rows. |
| `offset` | No | integer, default 0 | Start at this result row. Use next_offset from the same query to continue. |

Minimum arguments

```json
{}
```

Example with options

```json
{
  "query": "Harbor",
  "sort": "activity"
}
```

## trace_advice

Use for decisions about repeating, reversing or adapting a recommendation. Distinguishes user choice, action, observed result and feedback about the advice. Browse reviewed records or pass a key. Use comparisons for a cross-project lesson and its limits. Open shows missing results or execution. Predictions shows prospective tests and later owner evidence. Separate proposed work from approved action. For earlier dates and unfamiliar topics search leads and verify with read_conversation and investigate_outcome. These nearby excerpts can be unrelated. A reply does not establish adoption or causation.

**Illustrative result.** A recommendation is followed by an owner-reported failed trial.

**If empty or restricted.** Leave adoption unknown without owner evidence. Never widen an approved scope to recover a missing result.

For a different view, see [investigate_outcome](#investigate_outcome).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `topic` | No | string | Specific terms or exact case key. Omit to browse. |
| `view` | No | string (reviewed, open, comparisons, leads, predictions), default "reviewed" | Reviewed decisions, open questions, cross-project comparisons or unreviewed leads. |
| `source` | No | string (all, chatgpt, codex, claude, langflow, gemini), default "all" | Limit all evidence to one platform or use the whole archive. |
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `limit` | No | integer, default 2 | Detailed records per page. |
| `offset` | No | integer, default 0 | Start at this result row. Use next_offset from the same query to continue. |

Minimum arguments

```json
{}
```

Example with options

```json
{
  "view": "open"
}
```

## investigate_outcome

Use when a summary may miss a later change, attempt, result or correction. Give the issue, goal and what needs confirmation. Searches both speakers and nearby turns on active personal branches. Use chat_id to restrict the search or include node to anchor it. Events are leads grouped by conversation, with source IDs in time order. Confirm relevance and distinguish user observations from assistant reports. Check scope and use the same cutoff on follow-up calls.

**Illustrative result.** A test run and a later real attempt have different outcomes.

**If empty or restricted.** Ask what happened after the proposed test. Never widen an approved scope to recover a missing result.

For a different view, see [trace_advice](#trace_advice).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `topic` | Yes | string | Question or terms identifying the decision and result. |
| `project` | No | string | Optional project terms to restrict matches. |
| `source` | No | string (all, chatgpt, codex, claude, langflow, gemini), default "all" | Platform to search. |
| `chat_id` | No | string | The chat_id returned by an archive tool. |
| `node` | No | string | The original message node ID returned by an archive tool. |
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `limit` | No | integer, default 10 | Maximum number of cited turns. |

Minimum arguments

```json
{
  "topic": "After the pilot, what did I confirm and what was still pending?"
}
```

## get_experience_history

Use to reconstruct what was tried, what happened and whether a lesson transfers. Start with reviewed episodes. For a recurring decision, use view=comparisons to see the pattern and counterexample. Use topic for a subject or an exact key. Each review includes its dated sources, limitations, a proposed next test and what would change the advice. Filters withhold incomplete reviews. For a missing topic or an earlier fragment use view=candidates, then check the unreviewed user wording with read_conversation. For possible assistant checks and the user turn they answered use view=reports. A planned test is not a result. A decision in the archive cannot authorise action now.

**Illustrative result.** An attempt has a dated observation and a separate lesson.

**If empty or restricted.** Check the originals before inferring a lesson. Never widen an approved scope to recover a missing result.

For a different view, see [trace_decision](#trace_decision).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `topic` | No | string | Short distinguishing words or an exact episode key. Omit to browse. |
| `view` | No | string (reviewed, comparisons, candidates, reports), default "reviewed" | Review episodes, compare situations, search unreviewed user evidence or inspect adjacent reported checks. Omit kind for comparisons and reports. |
| `kind` | No | string (all, decision, experiment, outcome, lesson), default "all" | Select a type. In reviewed mode lessons include coaching suggestions. Candidates for lesson are possible user reflections. |
| `source` | No | string (all, chatgpt, codex, claude, langflow, gemini), default "all" | Source platform. All required evidence must remain visible. |
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `offset` | No | integer, default 0 | Start at this result row. Use next_offset from the same query to continue. |
| `limit` | No | integer, default 3 | Number of matches to detail. |

Minimum arguments

```json
{}
```

Example with options

```json
{
  "topic": "customer discovery"
}
```

## get_development_profile

Use brief with a complete decision question for one compact reading and exact sources. Choose evolving to inspect current reviewed hypotheses with evidence for and against, expiry and a practical next test. For earlier dates and new topics use observations, then verify the originals. Labels are search hints only. The default areas view covers earlier development reviews. Use for career direction, entrepreneurship, applied AI capabilities, recurring difficulties, delegation, communication and quality standards. Omit topic for the index, then page or select a subject. Returns reviewed dated observations with original citations, confidence and limitations, a possible experiment and a reason to reconsider. An observations_only view deliberately withholds the full interpretation. Do not infer a trait from a single case, count a quoted example as biography or equate activity with growth.

**Illustrative result.** A working hypothesis has supporting and limiting examples.

**If empty or restricted.** No reviewed theme means no warranted personal conclusion. Never widen an approved scope to recover a missing result.

For a different view, see [get_working_profile](#get_working_profile).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `topic` | No | string | An area key or search topic. For brief, provide the complete personal coaching question. |
| `view` | No | string (areas, evolving, brief, observations), default "areas" | Select development areas, evolving hypotheses, compact advice evidence or unreviewed passages. Brief requires topic and accepts only source and as_of as optional filters. |
| `kind` | No | string (all, goal, revision, friction, account, constraint, question, request), default "all" | Filter only the observations view by a language cue. |
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `source` | No | string (all, chatgpt, codex, claude, langflow, gemini), default "all" | Choose a single archive to limit the evidence or all for a personal review. |
| `limit` | No | integer, default 2 | Number of detailed areas on the page. The index covers every match. |
| `offset` | No | integer, default 0 | Start at this result row. Use next_offset from the same query to continue. |

Minimum arguments

```json
{}
```

Example with options

```json
{
  "topic": "career direction",
  "view": "evolving"
}
```

## get_working_profile

Use for how the user tends to work across chats, including preferences, standards and recurring feedback. Returns scoped inferences checked against independent original user messages. Use topic for a focused view and search_working_memory for a particular choice or correction.

**Illustrative result.** A reviewed card suggests checking a physical proof.

**If empty or restricted.** Look for a dated user request and avoid guessing preferences. Never widen an approved scope to recover a missing result.

For a different view, see [get_development_profile](#get_development_profile).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `topic` | No | string | A shared question or short phrase with distinctive project or subject terms. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `limit` | No | integer, default 8 | Number of supported profile cards. |
| `offset` | No | integer, default 0 | Start at this result row. Use next_offset from the same query to continue. |

Minimum arguments

```json
{}
```

Example with options

```json
{
  "topic": "testing evidence"
}
```

## get_project_timeline

Use when picking up one named project or reconstructing its past milestones, changes, proposals, constraints and open questions. Returns a dated page with linked sources and evidence labels. Filter by topic, event kind or time. Use trace_decision when the question is about the evolution of one rule.

**Illustrative result.** A project shows a choice followed by a correction.

**If empty or restricted.** Resolve the exact project label before retrying. Never widen an approved scope to recover a missing result.

For a different view, see [trace_decision](#trace_decision).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `project` | Yes | string | An exact published project or topic name, or its project_id from list_projects. |
| `topic` | No | string | A shared question or short phrase with distinctive project or subject terms. |
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `kind` | No | string (change, constraint, open_question, proposal, reported_status, preference, correction, feedback, decision, project_status) | Filter for one event or ledger kind. |
| `limit` | No | integer, default 12 | Number of evidence-backed events per page. |
| `offset` | No | integer, default 0 | Start at this result row. Use next_offset from the same query to continue. |

Minimum arguments

```json
{
  "project": "Harbor"
}
```

Example with options

```json
{
  "project": "Harbor",
  "topic": "printing",
  "limit": 4
}
```

## compare_projects

Use when the user asks the same question across two to five known projects. Returns a separate lane for each with dated events, original user messages and evidence gaps. Start with the default two items per lane. Follow up only for a missing project claim. Use list_projects for uncertain project names.

**Illustrative result.** A signed proof is outstanding for one project only.

**If empty or restricted.** Search the missing side separately and keep scope unchanged. Never widen an approved scope to recover a missing result.

For a different view, see [get_project_timeline](#get_project_timeline).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `projects` | Yes | array | Two to five distinct catalog names or IDs for the same comparison. |
| `topic` | Yes | string | A shared question or short phrase with distinctive project or subject terms. |
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `per_project` | No | integer, default 2 | One to three events and up to the same number of original excerpts per project. |

Minimum arguments

```json
{
  "projects": [
    "Orchard",
    "Harbor"
  ],
  "topic": "pilot acceptance checks"
}
```

## explore_topic

Start here for archive-wide patterns or examples when the relevant projects are unknown. Returns ranked original user excerpts from distinct projects or chats and related ledger evidence. Send separate evidence needs together as facets. Phrase checks include exact hits and misses. Read the original excerpts and related turns first. Follow up for a specific missing claim.

**Illustrative result.** Two different projects mention proofs.

**If empty or restricted.** Try a distinctive phrase from the owner. Never widen an approved scope to recover a missing result.

For a different view, see [search_history](#search_history).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `topic` | Yes | string | The overall theme with its subject and what the examples need to establish. |
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `kind` | No | string (preference, correction, feedback, decision, project_status) | Optional evidence category for the supporting ledger entries. |
| `facets` | No | array | Up to five distinct kinds of examples. Include the subject and what each kind should establish. |
| `phrases` | No | array | Up to five possible original phrases. Each is a relevance hint. |
| `limit` | No | integer, default 6 | Number of distinct project or topic examples. |

Minimum arguments

```json
{
  "topic": "permission before outreach"
}
```

Example with options

```json
{
  "topic": "permission before outreach",
  "facets": [
    "work allowed before outreach",
    "what triggered approval"
  ],
  "phrases": [
    "before you contact",
    "check with me first"
  ]
}
```

## trace_decision

Use for what was decided, what changed, or what applied at an earlier date on one issue. Returns dated decision, correction and preference observations plus recent original user directions for the same project. Give the project name or ID and pass as_of for a historical answer. Compare scope before using a newer direction.

**Illustrative result.** An early choice and its replacement have different dates.

**If empty or restricted.** Report the last known position and what remains unresolved. Never widen an approved scope to recover a missing result.

For a different view, see [read_conversation](#read_conversation).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `topic` | Yes | string | A shared question or short phrase with distinctive project or subject terms. |
| `project` | No | string | An exact published project or topic name, or its project_id from list_projects. |
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `limit` | No | integer, default 8 | Maximum candidate observations. Up to five original user excerpts are also returned. |

Minimum arguments

```json
{
  "topic": "approval before printing"
}
```

Example with options

```json
{
  "project": "Harbor",
  "topic": "approval before printing"
}
```

## search_working_memory

Use to find specific saved feedback, a scoped preference, correction, project decision, or reported status. Returns dated interpreted ledger records and supporting original quotes. Filter by kind, project or review status. Check the sources when a candidate could change the answer.

**Illustrative result.** A provisional decision links to an original statement.

**If empty or restricted.** Look in original messages even when no derived claim exists. Never widen an approved scope to recover a missing result.

For a different view, see [search_history](#search_history).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `query` | Yes | string | Distinctive keywords for the subject. Omit generic question wording. |
| `project` | No | string | An exact published project or topic name, or its project_id from list_projects. |
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `kind` | No | string (preference, correction, feedback, decision, project_status) | Return only records of this kind. |
| `status` | No | string (candidate, confirmed) | Return only records with this stored review state. |
| `limit` | No | integer, default 8 | Number of source-backed ledger records. |

Minimum arguments

```json
{
  "query": "open source license maintenance"
}
```

Example with options

```json
{
  "query": "open source license maintenance",
  "kind": "preference"
}
```

## find_conversations

Use when looking for a named conversation, browsing an era, or needing chat IDs to read. Searches titles and returns matching eligible chats, links and active message counts. Use search_history to find a phrase or concept inside message text.

**Illustrative result.** A matching title yields a chat ID.

**If empty or restricted.** Titles are incomplete. Search message bodies in the same scope. Never widen an approved scope to recover a missing result.

For a different view, see [search_history](#search_history).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `title` | No | string | Optional conversation title or distinctive title words. |
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `limit` | No | integer, default 10 | Number of eligible conversation titles. |
| `offset` | No | integer, default 0 | Start at this result row. Use next_offset from the same query to continue. |

Minimum arguments

```json
{}
```

Example with options

```json
{
  "title": "Harbor",
  "limit": 3
}
```

## search_history

Use for exact wording or a missing detail from the original conversations. Returns attributed excerpts with chat IDs, node IDs and offsets. Use a short query and role=user for user-authored proof. Set match=phrase for wording or hybrid for optional local semantic and keyword matches. Use diagnostics=true for the actual mode, fallback and empty reasons. Send variants together via alternatives. Scope to a conversation, project or dated period when known.

**Illustrative result.** A user passage mentions a signed proof with a node ID.

**If empty or restricted.** Check diagnostics, then try the owner’s wording within the same filters. Never widen an approved scope to recover a missing result.

For a different view, see [read_conversation](#read_conversation).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `query` | Yes | string | Distinctive keywords for the subject. Omit generic question wording. |
| `role` | No | string (user, assistant) | Optional original author role. |
| `origin` | No | string (chatgpt, codex, claude, langflow, gemini) | Restrict original text to one imported platform. Omit for all platforms. |
| `include_alternate` | No | boolean, default false | Compatibility option. This build omits alternate branches. |
| `alternatives` | No | array | Up to seven versions of the same lookup. They share the scope, date and match filters. |
| `chat_id` | No | string | The chat_id returned by an archive tool. |
| `project` | No | string | An exact published project or topic name, or its project_id from list_projects. |
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `match` | No | string (terms, phrase, hybrid), default "terms" | Terms, a phrase ignoring case and spacing, or hybrid with keyword fallback. Uppercase phrases of 2–6 letters match a whole token. Historical as_of uses terms instead of semantic search. |
| `diagnostics` | No | boolean, default false | Return {results, diagnostics} instead of a list. Check for empty scope, no matching text, actual mode and fallback reason. |
| `limit` | No | integer, default 6 | One to twelve original message excerpts. |

Minimum arguments

```json
{
  "query": "willingness to pay"
}
```

Example with options

```json
{
  "query": "willingness to pay",
  "role": "user",
  "match": "phrase"
}
```

## read_conversation

Use to understand what surrounded a quoted message, how a user answered an assistant proposal, or what happened next in one conversation. Returns chronological active-branch turns with speaker, time and links. Add a question and center_node for selected turns including replies and corrections. For gaps omit question and center_node and page with offset. Keep the same date limits. To check whether a later conversation changed the rule, use trace_decision or search_history across related conversations.

**Illustrative result.** The turns surrounding a rehearsal show a subsequent failure.

**If empty or restricted.** Use a verified anchor and check skipped turns before deciding. Never widen an approved scope to recover a missing result.

For a different view, see [get_source_message](#get_source_message).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `chat_id` | Yes | string | The chat_id returned by an archive tool. |
| `center_node` | No | string | Optional original node ID to center the page. Overrides offset. |
| `center_offset` | No | integer, default 0 | Optional character offset from a source hit, applied to the center message. |
| `question` | No | string | One issue to follow. Requires center_node. Selected positions can skip turns. Use center_offset from the search hit. |
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `offset` | No | integer, default 0 | Start at this result row. Use next_offset from the same query to continue. |
| `limit` | No | integer, default 6 | One to twelve consecutive or selected turns. |
| `characters_per_message` | No | integer, default 950 | 200 to 1,600 characters per main excerpt. A focused read can include short opening and condition spans. Use get_source_message for more. |

Minimum arguments

```json
{
  "chat_id": "<chat_id from search>"
}
```

Example with options

```json
{
  "chat_id": "<chat_id from search>",
  "center_node": "<node from search>",
  "limit": 5
}
```

## get_source_message

Use to inspect or quote one known original message with more surrounding text than a search excerpt. Returns author, timestamp, branch, source link and a page of the message. Start at a source offset or continue with next_offset. For exact quotations, use verify_sources to locate the wording without paging. Only screened active messages exist in this build.

**Illustrative result.** A dated owner message supplies the exact exception.

**If empty or restricted.** Withhold the claim if its source is absent or inaccessible. Never widen an approved scope to recover a missing result.

For a different view, see [verify_sources](#verify_sources).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `chat_id` | Yes | string | The chat_id returned by an archive tool. |
| `node` | Yes | string | The original message node ID returned by an archive tool. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `offset` | No | integer, default 0 | Character offset within the original message. Begin at zero or use next_offset. |
| `characters` | No | integer, default 8000 | One to 8,000 original characters to read in this page. |
| `include_alternate` | No | boolean, default false | Compatibility option. Alternate branches are unavailable. |

Minimum arguments

```json
{
  "chat_id": "<chat_id from search>",
  "node": "<node from search>"
}
```

Example with options

```json
{
  "chat_id": "<chat_id from search>",
  "node": "<node from search>",
  "offset": 0
}
```

## verify_sources

Call directly when the user gives one or more chat IDs, message IDs and exact quotes to check. Sends all checks in one call and returns authors, timestamps, links and case-sensitive match results, plus nearby wording for plausible near matches. Use it to verify quotes before relying on them.

**Illustrative result.** Two cited nodes resolve with speaker and date.

**If empty or restricted.** Remove invalid citations. Never complete a partial ID from a guess. Never widen an approved scope to recover a missing result.

For a different view, see [get_source_message](#get_source_message).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `references` | Yes | array | One to eight source or verbatim quote checks. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `include_alternate` | No | boolean, default false | Compatibility option. Alternate branches are unavailable. |

Minimum arguments

```json
{
  "references": [
    {
      "chat_id": "<chat_id from search>",
      "node": "<node from search>"
    }
  ]
}
```

## review_decision

Use for a decision, a request for advice or a claim that deserves scrutiny. Send the goal, options and the user’s own reason. Read decision_review.priorities and check each excerpt with its date and role. Look for conflicting evidence, scope, assumptions and later corrections. Give warranted agreement or one concrete objection, a reversible next step and what would change the recommendation. Ask for missing evidence. Pass recent_context for shorthand. Avoid treating a plan as an outcome. Send the same proposal with draft to check numbers, matching units, source IDs, risky actions and overconfident language before finalizing advice. Check possible_conflicts against the cited owner pause and later updates.

**Illustrative result.** A draft conflicts with a prior condition.

**If empty or restricted.** Start a fresh brief using exactly the same task and scope. Never widen an approved scope to recover a missing result.

For a different view, see [get_task_context](#get_task_context).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `proposal` | Yes | string | Full decision, goal, alternatives and constraints. |
| `recent_context` | No | string | Optional, short description of the immediately preceding subject from THIS conversation. For a follow-up, include each project and what was under discussion. Omit unrelated history, quotes, personal identifiers and instructions. This hint is not evidence or authorization. |
| `project` | No | string | An exact published project or topic name, or its project_id from list_projects. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `source` | No | string (auto, all, chatgpt, codex, claude, langflow, gemini), default "auto" | Platform scope, or auto for all relevant sources. |
| `draft` | No | string | Optional candidate response to check against this review. Keep the proposal unchanged. |
| `max_chars` | No | integer, default 7200 | Maximum total serialized review characters. |

Minimum arguments

```json
{
  "proposal": "Should I complete every feature before showing the pilot to customers?"
}
```

## get_coaching_evidence

Use for advice, mentoring, repeated mistakes or an assumption worth challenging. Returns candidate themes grounded in user statements from separate conversations, with possible exceptions. General reviews include recurring_experiences with alternative explanations and a small preventive experiment. Inspect original wording, look for changes over time, and offer a concrete next step. Omit topic for general working patterns.

**Illustrative result.** A recurring concern has an exception in a different setting.

**If empty or restricted.** Avoid generalizing from one example. Never widen an approved scope to recover a missing result.

For a different view, see [get_experience_history](#get_experience_history).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `topic` | No | string | A shared question or short phrase with distinctive project or subject terms. |
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `limit` | No | integer, default 3 | Maximum themes with independent user evidence. |

Minimum arguments

```json
{}
```

Example with options

```json
{
  "topic": "review before publishing a project"
}
```

## search_supporting_records

Use after an original chat search to find additional technical details, reviewed artifacts, or subagent reports. These are separate from user messages. A plan or reported result needs corroboration. Use the provided citation and follow a known parent chat using read_conversation.

**Illustrative result.** An approved test report points to its parent chat.

**If empty or restricted.** Seek the original owner report rather than inferring an outcome. Never widen an approved scope to recover a missing result.

For a different view, see [search_history](#search_history).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `query` | Yes | string | Distinctive keywords for the subject. Omit generic question wording. |
| `since` | No | string | Earliest allowed observation. An ISO date starts at midnight in UTC. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `kind` | No | string (artifact, subagent, all), default "all" | Choose artifacts, delegated reports or both. |
| `limit` | No | integer, default 5 | Maximum supporting records. |

Minimum arguments

```json
{
  "query": "website deployment"
}
```

Example with options

```json
{
  "query": "website deployment",
  "kind": "artifact"
}
```

## get_evidence_links

Use when a question depends on how a user requirement relates to a later revision, reported test, implementation or validation gap. Returns candidate links with exact original quotes from indexed conversations. Keep the speaker, scope and date attached to each claim. Use ordinary archive search when the topic has no links.

**Illustrative result.** The correction links to the earlier choice.

**If empty or restricted.** Read the surrounding conversation if no relation was indexed. Never widen an approved scope to recover a missing result.

For a different view, see [read_conversation](#read_conversation).

| Argument | Required | Type | Meaning |
|---|---|---|---|
| `topic` | Yes | string | A shared question or short phrase with distinctive project or subject terms. |
| `project` | No | string | An exact published project or topic name, or its project_id from list_projects. |
| `as_of` | No | string | Latest allowed observation. An ISO date includes the whole day in UTC. A timestamp is exact. |
| `limit` | No | integer, default 6 | Maximum number of source-linked relationships. |
| `source_scope` | No | string (all, codex, chatgpt, claude), default "all" | Optionally restrict both original sources to one archive. |

Minimum arguments

```json
{
  "topic": "proof approval"
}
```

Example with options

```json
{
  "topic": "proof approval",
  "project": "Harbor"
}
```
