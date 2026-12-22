# Refresh, recover or withdraw

## Record a useful miss

Feedback is voluntary and separate from the read-only MCP server. To keep one observation locally, choose an unused file outside all snapshots and software repositories.

```text
python -I -B -X utf8 builder.py feedback --tool get_task_context --rating partial --issue timing --out <private-feedback-file>
```

Only the UTC day, software version, tool and fixed categories are recorded. No question or source text is required. A rating does not change rankings or create a new personal claim. Review recurring misses privately. To report a bug, make a fresh fictional example rather than sharing your archive or feedback files.

The unit of storage is a verified snapshot. An update rebuilds the selected archive from reviewed source data. Preserve originals under the owner's agreed retention policy. Never roll back an active client to a snapshot that restores a withdrawn permission.

## Refresh a guided installation

Use the absolute installation directory you chose at setup in place of `<private-home>`.

```text
python -I -B -X utf8 builder.py refresh --home <private-home>
python -I -B -X utf8 builder.py check --home <private-home>
```

Refresh revokes existing managed grants before changing scope. Request complete replacement exports, including older conversations you want to keep. A missing source can reduce coverage. Review changed conversation fingerprints and complete the revised plan in your private terminal. If you paused the review, resume with:

```text
python -I -B -X utf8 builder.py review --home <private-home>
```

After verifying the new inventory, replay a previously known private question, one changed condition, an unknown and a withdrawn lookup. Reconnect each authorized client using a new grant and the newly generated private project. See [guided setup](GUIDED.md) and [client connection](MCP_SERVER.md).

For advanced manual builds with `init`, `inspect` and `build`, use new plans and release paths. Remove obsolete approvals, recheck reviewed supplements and never patch serving snapshots. These explicit operator commands do not participate in the guided grant lifecycle.

## Upgrade from an older snapshot format

Personal Memory Builder 1.0.0 uses `builder-release-v2`. Rebuild a fresh private installation from your approved exports when moving from an older `builder-release-v1` snapshot. Review current eligibility and exclusions again. Do not edit an old manifest or use restore to convert format versions.

## Local restore drill

Disconnect any affected managed client and close raw readers first. Use the current verified snapshot path and its owner ID, available to its trusted local operator. Restore into a new absolute directory outside the checkout and all serving installations.

For a guided installation, first run `builder.py check --home <private-home>`. In your own private terminal, read `state.json` from that home directory. Stop if `pending` is true. The `owner` field gives the ID, and the snapshot path is the home directory followed by `snapshots` and the value of `current`. Keep these values private. From PowerShell, with `$vault` set to the home directory, you can perform the check without copying these values into a chat.

```powershell
$state = Get-Content -Raw -LiteralPath (Join-Path $vault "state.json") | ConvertFrom-Json
if ($state.pending) { throw "Finish local review first" }
$snap = Join-Path (Join-Path $vault "snapshots") $state.current
python -I -B -X utf8 builder.py verify --owner $state.owner --release "$snap"
```

```text
python -I -B -X utf8 builder.py restore --owner <id> --release <verified-snapshot> --out <private>/recovery/trial1
python -I -B -X utf8 builder.py verify --owner <id> --release <private>/recovery/trial1
```

Test a direct citation and a denied one in the restored path through `builder.py ask`. This is a plaintext local restore rehearsal. The command copies allowlisted snapshot files and verifies their integrity and owner binding. It does not create a guided installation or new permission. Never restore grants, state files, client configurations or an old approval as a means of reactivating access.

For device-loss recovery, retain the exact code version, interpreter and optional dependencies, approved source exports, review specifications, evaluation files and policy-approved snapshot in a separately controlled backup. Keep its recovery credentials separately. Test read-back, decryption if applicable and restoration from the backup destination. A checksum alone cannot establish an off-device restore. Remove or withhold superseded records according to the owner's latest explicit retention policy.

## Disconnect and withdraw

If a conversation disappears from a **complete** replacement export, its old approval is removed. It is absent from the review list, so you cannot mark that missing row permanently excluded there. If the ID returns, the owner must review it individually. Explicitly exclude it then. The older snapshot stays readable by local programs until you remove it yourself.

An exclusion applies to one conversation ID. A quotation or a copy in another chat can survive, even when a recognized branch is withheld. Check related conversations and search for the original wording. Exclude remaining copies individually. A saved restore point can still contain withdrawn conversations, so re-screen it before any new access.

For either managed client, use the exact installation directory. Replace the client name with `claude-code` when appropriate.

```text
python -I -B -X utf8 builder.py disconnect --home <private-home> --client codex
```

Close the client and check that new calls cannot use the grant. Other programs with access to the files may still read them. To withdraw material, revoke all affected connections and review exclusions before rebuilding. Check direct lookup, phrase search, project history and derived briefs in the updated snapshot.

For a deletion inventory and scope preview:

```text
python -I -B -X utf8 builder.py remove --home <private-home> --dry-run
```

The removal preview is not a global purge. Confirm any manual destructive action with the owner. Inspect all affected data and backup locations including raw exports, plans, previous snapshots, model service transcripts and external artifacts. A local revocation cannot recall text already delivered to an assistant.
