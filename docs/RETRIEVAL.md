# Finding and reading decisions

Begin with `get_task_context` and the complete current request. For “What now?” include just the immediately preceding subjects in `recent_context`. An unknown or ambiguous subject can produce `missing_scope`. Ask one question that distinguishes the options. When a shared name and a second clue match distinct user descriptions, `focus.options` can link to two or three short unreviewed sources. Use them only to ask which subject was meant. Without safe distinguishing evidence ask for one detail. Use `list_projects` to locate an exact catalog name or ID.

Use `project` to restrict the brief to one project. Original-message search groups screened chats by their registered project. An exact registered name can work even when `list_projects` has no derived records for that project. A scoped brief’s `archive_through` reports the last eligible original message date. If `focus.partial` is true, verify the original user turns with `search_history` before relying on a past decision. Some turns are eligible for reading but excluded from summaries. For comparisons omit that field and include each subject in the request. With two to five known project names, `compare_projects` returns separate results even for unresolved projects. Check the original text on every side. An `unreviewed_leads` entry is additional original text outside the reviewed events. Recheck it separately before updating a decision. A missing side needs an independent search with the same dates and source restrictions. Neither the longest thread nor the latest message automatically decides the question.

## Find an anchor

Suppose two teams are considering a print order. Here are illustrative arguments for `search_history`.

```json
{
  "query": "Orchid print order",
  "project": "Orchid",
  "role": "user",
  "match": "hybrid",
  "diagnostics": true,
  "as_of": "2025-01-05"
}
```

* `terms` is the default offline keyword search. `phrase` ignores case and repeated whitespace. Uppercase phrases of two to six letters match a whole token. Use `verify_sources` for exact case-sensitive quotations.
* `hybrid` combines text matches with optional local semantic neighbors. It can split a clear two-sided comparison. Explicit `alternatives` take precedence. The same filters apply to each probe. Inspect the passage even if the title looks right.
* The default is a list. Each hit includes `match_used`. With `diagnostics` the response contains `results` and `diagnostics`. Check `match_used` and `fallback_reason`. The example above uses terms because `as_of` disables semantic lookup. A search can also fall back when no local index is installed. `empty_scope` means no eligible messages within these filters. `no_matching_text` means the search returned no match among eligible messages. Neither authorizes widening the search. With an unknown or ambiguous project, diagnostics report `project_not_resolved` and no search runs.
* Preserve the search result’s `chat_id`, node and offset. A user turn can include quoted text or a hypothetical. A speaker label alone cannot establish whose opinion it expresses.

## Follow one issue

For example, if search returned the following identifiers, call `read_conversation` with these arguments.

```json
{
  "chat_id": "orchid",
  "center_node": "n2",
  "center_offset": 0,
  "question": "Which printing conditions changed?",
  "as_of": "2025-01-05"
}
```

The reader selects both sides of an exchange. The speaker filter used to find the anchor does not hide replies. Dates use UTC. Retain any `since` and `as_of` throughout the read. Selected positions are zero-based within the eligible conversation. Omit `question` and `center_node` to page gaps by position with the same dates. `clock_conflict` means message order and recorded times differ. Check the original proposal before interpreting a short reply, especially with `missing_predecessor`.

Offsets count characters from zero in the screened text. The end is exclusive. Short additional spans can expose an opening or a condition beyond the main excerpt. Keep separate spans distinct. Use `get_source_message` and `next_offset` for any unfinished wording. Recheck exact quotes with `verify_sources`. State the earlier rule, what the owner changed and which exceptions survived. Cite each relevant speaker, date, conversation and node. An original hypothesis describes what someone expected. Check a later observation under matching conditions before claiming it worked. Distinguish assistant reports from observed results. Old permissions do not authorize actions now.

## Optional local search

The keyword path needs no external packages or downloads. For semantic search the owner supplies a trusted BGE-small-compatible 384-dimensional ONNX encoder and tokenizer. The optional Python dependencies are NumPy, ONNX Runtime and tokenizers. See [embeddings and extraction](EMBEDDINGS_AND_EXTRACTION.md). The builder uses CPU inference with normalized CLS vectors. The local index covers screened active user and assistant turns. Imported provider vectors cannot encode a new query.

The archive metadata binds the index to the owner and archive. It records asset hashes, dimensions, per-role chunk counts, elapsed build seconds and zero provider calls. The reader verifies hashes and message offsets before loading the model. A broken or incomplete optional release fails verification. Rebuild into a fresh destination without a model to use keywords only. Local search rereads assets and validates offsets per call. This can be expensive for large archives. Relevance thresholds and English cue words are heuristics.

## Verification

Run `python -B -m unittest discover -s tests -p test_reader.py` from the project root. The invented archive exercises role, project, time and source boundaries, ambiguity, comparison coverage, reply order, clipped conditions, exact spans, keyword fallback, catalog negotiation and invalid cursors. The optional NumPy tests simulate the encoder to exercise index integrity, build and restore, and retrieval for both roles. They skip without NumPy. These checks do not establish live model quality or behavior in an external assistant.
