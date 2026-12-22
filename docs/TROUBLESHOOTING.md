# Troubleshooting

| Symptom | Check and repair | Proof before moving on |
|---|---|---|
| Python does nothing or opens a store | Select the real Python 3.11+ executable. Use the full path. Check the same executable in the MCP client. | `doctor` returns SQLite, FTS5 and the tool count |
| Missing or relative paths | Resolve the input, config, plan and release to absolute paths first. Use forward slashes inside Windows JSON. | Paths point outside this checkout and the destination is unused |
| No eligible conversations | Inspect source platform and filename, restriction and missing-date counts, and `shared`. Review specific author digests. | Counts and dates match the intended scope without blanket approval |
| Approval stale or conflicting ID | Freeze the intended source revision. Remove obsolete approvals. Review new content and conflicts before generating a fresh plan. | No ambiguous version entered the release |
| Memory or ZIP limit | Split upstream by whole conversations. Select only dialogue JSON where supported. Preserve original IDs and active chains. Never split a JSON array by raw byte offset. | Reconcile the sum of included, empty, held, restricted and unsupported input across files |
| Unknown project or unrelated hits | Check title, exact original phrase, source and date. Use the private project map and brief context. Multiple matching threads may need a narrower question. | Correct evidence appears without importing another project's approvals |
| No reviewed cards | Baseline leads are available without manual interpretations. Inspect `bindings`, quotations, independent families, scope, expiry and contrary evidence. | A complete card renders and falls back to observations or disappears after a filter removes required evidence |
| API staging rejected | Check the screened release, approved modes and cap. Resolve oversized or failed items before a new run. Never automatically repeat paid calls. | IDs, quotes, roles, vector dimensions and counts reconcile |
| Unknown or missing tool | Restart in the dedicated generated project. Check workspace trust and approval, then run `test-connection --home <private-home> --client codex` (or `claude-code`). | The protocol probe passes and a fresh client uses a permitted source with the required date and citation |
| Release checksum failure | Stop serving it. Do not edit the manifest. Restore a known approved copy or regenerate from reviewed inputs. | Verification, denied lookup and independent citation pass on the new path |
| Guided connection expired after review or refresh | Finish private review, run `check` and create a new approved grant. Use the freshly printed project. | The prior grant rejects future calls and the new protocol probe reports the intended snapshot counts |
| Interrupted interactive review | Keep the private installation folder untouched. Resume with `review --home <private-home>` in a private terminal. | The current selected inputs and approval inventory are reconciled |
| A release was exposed to the wrong account | Disconnect the managed grant, close other readers, identify downstream copies and notify the owner. Reauthorize only in the intended account. | Check old access fails and the new client only sees its own snapshot |

The builder intentionally refuses to overwrite existing artifacts. If an interrupted attempt leaves temporary material, protect it as sensitive and confirm its exact scope before cleanup.
