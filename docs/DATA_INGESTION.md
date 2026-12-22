# Data ingestion

Choose files you are authorized to review privately. The builder reads export files in place, never extracts ZIP members to disk and never writes to the original files. It accepts an export from a synced folder with a warning. Select a local file where possible and choose an owner-only, non-synced directory for every private output.

## Obtain an export

The provider instructions below were checked on 22 December 2026. Providers can change export availability and formats. The example filenames describe layouts this builder supports, and the provider may distribute a different layout. Keep the original download unchanged, avoid sharing it in chat and never supply login tokens or credentials.

### ChatGPT account export

1. Sign in to your own ChatGPT account and open your settings.
2. In Data Controls, request and confirm an export.
3. Follow the download message you receive from OpenAI. Save the resulting ZIP privately. Select it in the builder with the ChatGPT format.

Supported examples include a ZIP with `conversations.json` or `conversations-001.json` and other conversation shards, or an individual JSON file containing the conversation array. If the export is delayed or the option is unavailable, consult the current provider guidance. [OpenAI Help Center](https://help.openai.com/en/articles/7260999-exporting-your-chatgpt-history-and-data)

### Claude account export

1. Sign in to your own account in Claude's web app or Claude Desktop.
2. Request your data from Settings > Privacy.
3. Use the link sent to the account's email address and save the download promptly. Choose Claude in the builder.

Supported examples are an array in `conversations.json` or a ZIP with that filename. Organization-managed accounts have additional export controls. Claude Code local JSONL, Cowork sessions, voice files, artifacts and working notes in account exports are outside this parser's supported schema. [Claude Help Center](https://support.claude.com/en/articles/9450526-export-your-claude-data)

### Codex local session files

Codex persists local session rollouts in JSONL. Locate the selected, completed sessions in your chosen Codex installation's local session store. A default CLI installation commonly uses a dated structure beneath `~/.codex/sessions/` and filenames such as `rollout-2024-01-01T00-00-00-<session-id>.jsonl`. The location and content depend on the client version and configuration. Only select finished files belonging to the intended owner, or copy the selected files into a private directory before inspection. A ZIP containing selected rollout files is also supported, including safely mergeable date segments of one session. The builder does not discover sessions automatically. The current persisted rollout schema is implementation-specific and is described in the [Codex recorder source](https://github.com/openai/codex/blob/main/codex-rs/rollout/src/recorder.rs) and [thread history source](https://github.com/openai/codex/blob/main/codex-rs/app-server-protocol/src/protocol/thread_history.rs).

An account export, server-side session, replay-only log or a different client may require a new parser. Gemini, Langflow and other source names have no native import in this version. Client MCP connection support is documented separately. The builder imports visible conversation text and omits attachment bodies and images.

## Supported text and branch policy

Python 3.11 or newer and the standard library are sufficient. The local adapter contract is `adapters.parse(Path, platform)`, returning normalized conversations and observation counters. Each conversation has `id`, `title` and `messages`. Each message has a `node` identifier, `role` (user or assistant), `created` (UTC epoch seconds or null) and `text`. IDs outside the safe identifier character set or over 120 characters are represented by a SHA-256-derived ID. No embedded title, prompt, source message or code block authorizes an action.

- **ChatGPT** follows `current_node` through `parent` to the root. Missing or invalid current paths reject the conversation. Alternate nodes, hidden messages, system messages and tool-directed messages are omitted.
- **Claude** uses the visible text and source UUID of each chat message. If present and non-null, `current_node` and `current_message_uuid` must be nonblank strings and agree. A conflict withholds the whole conversation, including for flat exports. Parent-linked conversations use an explicit current leaf, a single leaf or, when alternatives exist, the uniquely latest dated leaf. The last option estimates the selected branch and increments `estimated_current_branch`. Tied or missing dates during estimation, missing message UUIDs and ambiguous branches withhold the conversation. Flat messages preserve export order and any current selector must name the last message.
- **Codex** uses explicit completed user items or user events and assistant items/events with a `final_answer` phase. Recognized environment context and client instruction wrappers are omitted, along with commentary, reasoning and tool records. Duplicate channels are reconciled in order. Conflicting item IDs or ambiguous channel overlap withhold the session. Earlier assistant events without an explicit final phase are omitted. Replay messages are omitted because they can include inherited content or context never shown to the owner. Repeated turn text is retained when the source IDs are distinct. Rollbacks, edited or aborted turns and malformed identifiable segments withhold the whole session. A malformed segment without identifiable metadata stops inspection. Sessions lacking a valid header, delegated sessions and known ephemeral sessions are omitted. Segments with one session ID can merge when each has matching identity metadata, monotonic timestamps, non-overlapping date ranges and distinct message IDs. Supply these segments in one ZIP. When a source item lacks its own ID, the fallback identifies its line in the exact frozen JSONL segment via the segment hash. Retain the original privately if you need that local reference.

The parser excludes conversations when recognized restriction flags appear on the conversation or its messages, including metadata and alternate nodes. Recognized restrictions include `is_do_not_remember`, `do_not_remember`, known project-only or disabled memory scope, and ephemeral or disabled memory-mode flags. These are known fields. New restriction schema variants require a parser update and test. On duplicate identity, a known restriction takes precedence across the selected files.

## Understand the inventory

Read the private plan before building. A source file hash binds the plan to the selected export bytes. An approval binds to the owner, platform, source ID and hash of the normalized conversation. Date parsing requires a time-zone-aware timestamp or a numeric epoch. The plan reports UTC epoch seconds. Display the time zone explicitly when presenting dates. Untimed or out-of-range turns and conversations without a dated owner turn cannot be included. Credential patterns are masked locally, and held conversations require owner review. The preview used by the guided local review contains only sanitized dated turns of reviewable or included conversations.

Use the counters with their units. Each input reports:

- `selected_documents` and `ignored_members` count selected parser streams and ignored ZIP entries. `selected_bytes` counts selected uncompressed bytes.
- `selected_conversations = accepted_source_records + omitted_source_records`. This counts conversation records for ChatGPT/Claude and segment files for Codex. Multiple segments can contribute to one retained conversation.
- `retained_conversations` and `retained_messages` describe canonical rows returned by the adapter before cross-input decisions. `normalized_conversations`, `normalized_messages` and `normalized_bytes` count pre-deduplication normalized candidates for the memory budget.
- `restricted_conversations`, `duplicate_conversations`, `missing_dates`, `unsupported_records`, `nonactive_records` and `dropped_records` describe parser observations. Their units can be raw conversations, segments, nodes, or JSONL events, and observations can overlap. `unidentified_records` counts conversation records whose identity cannot be determined. `withheld_known_ids` counts unique known omitted identities within that file.

The combined plan contains one inventory row per known identity, `inventory_conversations`. The `disposition` is included, explicitly excluded, shared hold, identity/topic hold, no dated owner turn or restricted/ambiguous duplicate. Known restricted or ambiguous identities are shown with a generic private title, a reason, and no digest or preview. For the remaining rows, per-conversation `turns` shows the number of canonical visible turns, undated/out-of-range turns, empty turns, changed/masked turns and remaining dated turns. Changed/masked turns are an overlapping observation. The selected canonical turn count equals undated plus empty plus dated. `eligible_messages` is the sum of dated turns of included rows. Review the input counters alongside the inventory because omitted records without a trustworthy identity have no inventory row.

The builder preserves ChatGPT IDs and uses `claude:` or `codex:` namespaces for other platforms. Exact duplicates across selected files count once, conflicting versions stop inspection unless already excluded or withheld, and a restricted or ambiguous copy withholds every version of the identity. When a ChatGPT or Claude record supplies differing recognized ID aliases, every supplied identity is withheld. Duplicate ChatGPT or Claude IDs within one input are all withheld.

Use the inventory's exact `chat_id` for exclusions. A warning and the `unmatched_exclusions` count flag exclusions absent from the current inventory. Keep deliberate exclusions for missing records so they still apply on return. In the manual `shared: false` workflow, inspection stops if an unmatched exclusion corresponds to an available chat under a normalized or platform-prefixed ID. Check the exact inventory IDs in shared review before proceeding. An exact ChatGPT ID and a prefixed ID are distinct even when their suffixes match. Exclude both individually if needed.

As an extra safeguard for ChatGPT exports, the builder withholds a deeper title-prefixed `Branch ·` copy of an excluded or withheld original when both share the exact title family and first visible turn ID, role, text and valid timestamp. The comparison uses transient local hashes. `branch_copies_withheld` counts newly withheld copies. Renamed, undated or otherwise unidentifiable copies still require the owner's review and individual exclusion. Distinct owners use distinct roots and releases. When an approval no longer matches the conversation, inspect it again. An exclusion or source restriction overrides any approval.

## Limits and troubleshooting

JSON arrays are decoded incrementally, with limits on nesting, structures and record size. The default limits are 8 GiB total selected source-file sizes, 2 GiB total selected uncompressed data, 32 MiB per JSON conversation or Codex line, 128 MiB per Codex segment, 100,000 ZIP entries and a 32 MiB ZIP directory, a 1,000:1 selected-entry compression ratio, 80 levels of nesting and bounded record item counts. Archive entry names must be relative, unique and free from traversal, special file types and links. Encrypted or oversized selected members are rejected. Unrelated ZIP attachments are ignored without decompression.

Inspection also limits normalized candidates across the selected files to 100,000 conversations, 250,000 messages and 192 MiB serialized UTF-8, with at most 1,000 source files. Python objects, screening and the build can use more RAM than this serialized size. The parser is bounded and incremental, and the normalization interface retains bounded candidate rows in memory for identity reconciliation. Large imports may require smaller complete sets. Split only on whole conversations or disjoint supported segments, preserve the original exports, and review the coverage before building. Malformed JSON, invalid UTF-8, duplicate JSON keys, non-finite numbers and unpaired Unicode surrogates stop a document import. JSON account arrays and Codex records support UTF-8 and an initial UTF-8 BOM.

For an unsupported ZIP, check for one of the conversation filenames listed above. If a Codex rollout is truncated or has a newer or older variant, select a complete current export and check the documented parser coverage. Avoid manually restoring hidden text or treating alternate branches as active. A source path may come from a synced folder, but the private config, plan, build and local previews belong outside synced and version-controlled directories. Never upload exports to a troubleshooting service.

If adding a new parser, preserve the same contract, isolate the platform namespace and test identity, edits, role boundaries, dates, ambiguous records and exclusions with invented fixtures. Review the known provider schema before expanding eligibility. Reinspect old plans after an adapter upgrade, since the inventory and normalized content can change.
