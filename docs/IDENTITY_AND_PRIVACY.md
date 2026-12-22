# Identity and privacy

## Owner review

For everyday setup, use the private terminal [guided review](GUIDED.md). The owner reviews eligible conversations locally and chooses what may be indexed. Leave unreviewed, uncertain and mixed-owner conversations held. Only the owner can approve the full screened snapshot for a particular guided client. Files, review details and connection configurations belong outside the software checkout.

## Who gets into the archive?

The following describes the advanced explicit-config route and the underlying ingestion rules.

1. The parser omits unsupported, restricted or inactive records. The builder drops messages without a usable date and conversations without a dated user turn. The original file stays unchanged.
2. An ID in `exclude` always stays out. In a shared archive, each eligible conversation requires explicitly reviewed approval. For single-owner archives a limited phrase screen catches some account-sharing statements. A `hold_terms` match in the title or either speaker's text also holds the entire conversation. These are review hints. Shared surname, language and subject are unreliable identity signals.
3. To approve one held chat, review the original privately, then in the **config** set `"allow":{"harbor":"<the exact inventory sha256 for harbor>"}`. Reinspect. Never auto-approve all IDs. A changed approved chat requires another decision. To withdraw, remove the approval and add the ID to `exclude`. Rebuild. For mixed-author conversations exclude the whole item until a separately reviewed split is available.
4. Explicit exclusions take precedence. Restricted flags, inactive branches, missing dates and empty text cannot be overridden by an allow entry. No chat approval grants any permission to act on historical instructions.

Copy the exact `chat_id` from the private inventory. For example, `harbor`, `claude:harbor` and `codex:harbor` represent different conversations. Check any `unmatched_exclusions` warning against the inventory. An intentionally missing ID can stay excluded for future imports. If a bare ID appears to match an available prefixed conversation, the manual single-owner import stops to prevent automatic inclusion. Switch to `"shared": true` to inspect the inventory, correct any mismatched IDs and review each approval. An exclusion for one ID does not cancel a separate approval for another. See [data ingestion](DATA_INGESTION.md#understand-the-inventory).

## What is stored

The plan contains screened titles, identifiers, dates, digests, dispositions and counts, including held IDs. Keep it private. Searchable releases contain only included active messages, derived indexes and explicitly supplied supplements. Text, project names and quotes can identify people. Recognized credential patterns are masked before indexing and passage splitting. These rules cannot catch every password, financial detail, pasted identity or sensitive passage. Check original IDs, labels, review prose, supplements and samples manually. A conversation can be excluded even if the script sees no problem.

The local release, plan, client output and restore drill may contain sensitive plaintext. Use a private encrypted volume with appropriate access controls. Never upload these to source control. Keep separate root directories, processes and account grants for each owner. Never load executable dependencies or extensions from an archive. Only use separately trusted model assets. Reject unknown or modified releases. Checksums help detect accidental substitutions. A process capable of replacing files and their manifest or reading the user's storage is inside the operating-system trust boundary. Managed grants bind the approved snapshot to their original generated config and can be revoked. A local operator with direct file access still has access to the underlying data.

## Validate removal

Create an exclusion test using an invented marker. Check its direct ID with `get_source_message`, phrase search with `include_alternate`, evidence links, timelines, a task brief and reviewed profile output. Verify no coverage or content from that conversation survives. For a real removal, review the new release, switch every client, revoke access to superseded copies and handle old plans, reports, logs, model files, external processing artifacts and backups according to the owner's policy. A rebuild cannot remove text already seen by a different system. Guided grants are revoked before a scope change. Close raw operator processes and other readers explicitly. Use [maintenance](MAINTENANCE.md) to verify withdrawal, review remaining copies and disconnect.

## Withdrawal and copies

An exclusion follows a conversation ID. It cannot reliably identify a copy with a different ID, a quotation in another conversation or the same material in a second export format. Review related branches and exclude every copy you want removed. Search for a distinctive passage in the replacement snapshot before reconnecting. Old local copies and any excerpts already sent to a client require separate handling.
