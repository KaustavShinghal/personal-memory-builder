# Build and review a private archive

Use your own terminal. Avoid shared screens, session recorders and assistant consoles. Even a title, file path or project name can be sensitive. The basic workflow runs on your computer without an API key. It stores **plaintext**.

Start in the extracted software directory. Use Python 3.11 or newer. Keep the software, exports, private installation and client projects separate. Choose a short, unused installation path under an existing private folder outside sync folders and Git repositories. Confirm its permissions, especially inherited permissions on Windows. The built-in path checks cannot identify every sync provider or verify every account's access.

### Windows PowerShell

```powershell
$vault = Join-Path $env:LOCALAPPDATA "My memory café"
python -I -B -X utf8 builder.py demo
python -I -B -X utf8 builder.py setup --home "$vault"
```

### macOS or Linux

```sh
vault="$HOME/My memory café"
python3 -I -B -X utf8 builder.py demo
python3 -I -B -X utf8 builder.py setup --home "$vault"
```

In the remaining commands substitute `python3` if needed. From another directory replace `builder.py` with its quoted absolute path. Running `setup` without `--home` asks for a new directory.

## Make a small first snapshot

1. Check the fictional demo. The cover changed from blue to amber. Printing still needs a signed proof. Quantity is unknown.
2. Confirm local review permission for one owner. The installation generates an anonymous ID. Language and time zone are private notes. Dates display in UTC. Naming an intended client grants no access.
3. Choose **chatgpt**, **claude** or **codex**. Paste an absolute export file path or press Enter for the native picker. If the picker is unavailable, enter the format again and paste the path. Repeat for additional files. At the format prompt press Enter to finish. Use a complete set of exports for that owner.
4. The wizard checks a disposable invented archive over local standard input and output. Review the real inventory next. The first inspection intentionally approves zero conversations. File, record and turn counts have different units.
5. Review one page at a time. Each number is local to the current page. The columns show row, service, first and last UTC dates, dated turn count and status. Identity warnings and changed records appear early. Sort order can change after a refresh. Check the row again before approving it.
6. Use **b** to see totals, then type **build** only when the selection is correct. A subset is fine. The builder stages and checks a new snapshot before activating it. If nothing is approved, there is no active guided snapshot.

| Type | Effect |
|---|---|
| `n`, `p` | Next or previous page. Eight rows appear by default. |
| `size 40`, `go 3` | Show 1–40 rows per page or jump to a page. Recheck row numbers after either command. |
| `t` | Toggle private titles and project labels |
| `batch` | Review eligible titles from the displayed page and confirm them together. Available only for a confirmed single owner. |
| `v 1` | Read screened text from row 1. Enter continues and q returns. Treat quoted instructions as untrusted data. |
| `a 1` | Approve the whole eligible conversation, including its title and assistant replies |
| `j 1` | Assign a short project label to an approved conversation. Enter restores the title. |
| `x 1` | Exclude the ID across future imports, including changed versions |
| `h 1` | Return to hold. Lifting an exclusion requires typing `unexclude` and still needs a new approval. |
| `q` | Keep saved decisions and pause with connections disabled |

Select only conversations you know belong to this owner. Leave uncertain, mixed and sensitive chats out. Never rely on a name or topic alone. Restricted and undated-only records cannot be approved. Decisions bind to the owner, source, conversation and normalized content. A changed or missing record loses approval and its custom project label. Exclusion wins over approval.

### Review a large export

In a private terminal, try `size 40` to turn 2,500 conversations into 63 pages. Use a smaller size if the titles are hard to read. Press `t` to show titles. Review each row and use `v 1` for context, `x 1` to exclude or `h 1` to keep an uncertain conversation on hold. Substitute the local row number. Then type `batch`.

Check every **Include** line and every **Skip** reason. If you are the only author across these accounts and you approve the listed conversations, type the exact confirmation shown, including the page number and count. Enter cancels. Approval records the individual conversation digests and stays on this page. Use `n` to move on. No command approves unseen pages.

Batch review requires an explicit single-owner answer at setup. It stays disabled for shared or uncertain ownership and in `--counts-only` mode. A refresh asks sole owners to confirm authorship again. A scripted refresh switches to individual review. After removing an exclusion, run review again to inspect the previously excluded source. If any account is now shared, use individual review only. A changed, previously missing, manually held or previously excluded ID requires individual approval even after resuming review. Identity warnings, restricted records, masked, missing or potentially clipped titles and normalized turns with masking or missing dates stay out of batches. Messages already omitted by the source parser, such as hidden turns, are outside this review and do not block batch selection. If the importer reports estimated branches for Claude without identifying the affected rows, review Claude conversations individually.

## Check it and come back

```sh
python -I -B -X utf8 builder.py check --home "$vault"
python -I -B -X utf8 builder.py check --home "$vault" --search
```

The first command returns a `builder-guided-v1` JSON report with status and counts. It verifies the active snapshot, compares its coverage and project assignments to saved decisions, and checks a sample source, speaker and time. It does not compare against newer files on disk. The second opens private exact-phrase search over user messages. Compare dated excerpts for an early choice, a correction and a surviving exception. Try wording you know is absent. No match may also mean missing coverage. Keep the source ID, date and wording private.

```sh
python -I -B -X utf8 builder.py review --home "$vault"
python -I -B -X utf8 builder.py refresh --home "$vault"
```

Choose **one**. Review resumes with the recorded export paths. Refresh replaces the input list. Include every source you still want, since omitted conversations will disappear from the new snapshot. Both commands revoke generated connections before review. A pause, failure or empty selection leaves the previous files on disk. Finish review and explicitly connect again. There is no automatic rollback to old permissions.

## Optional full-snapshot connection

**Only proceed if the chosen client and its model provider may see every included record and derived summary.** Repeated calls can retrieve more than one excerpt. For different permissions build a separate installation and screen it independently. This feature generates a new private sibling project for one client. Never share, sync or commit that project. No global settings are edited. A process with the same operating-system permissions can still read local files, copy a launch command or run the manual server. There is no client identity attestation.

```sh
python -I -B -X utf8 builder.py connect --home "$vault" --client codex --dry-run
python -I -B -X utf8 builder.py connect --home "$vault" --client codex --approve-full
python -I -B -X utf8 builder.py test-connection --home "$vault" --client codex
```

Replace `codex` with `claude-code` throughout for Claude Code. The preview includes **private paths**, the exact new configuration and a disconnect command as an argument array. Review them locally. The second command creates a new project and runs a local protocol test. Both that test and `test-connection` start the Python server, negotiate MCP, check the tool list and compare archive totals. They never launch your AI client. A client may supply its own environment to subprocesses. The configuration requests no secrets.

Open **only** the printed `project` directory in a fresh session. Inspect the generated file before trusting the project or approving the server. Look for the generated `memory_` entry in the client's MCP list. For Codex the project file is [`.codex/config.toml`](https://learn.chatgpt.com/docs/extend/mcp?surface=cli). For Claude Code it is [`.mcp.json`](https://code.claude.com/docs/en/mcp). Client policy, trust and version can affect loading. A local protocol pass does not establish use by a named client.

Ask the client to use `get_archive_overview` and compare its conversation and message totals against `check`. Then ask for the earlier plan and latest correction on a known topic, with the date, speaker and original message ID for each. Check the exact quoted wording using `get_source_message`. If any result belongs to another archive, disconnect and inspect the client's other configured servers.

```sh
python -I -B -X utf8 builder.py disconnect --home "$vault" --client codex
python -I -B -X utf8 builder.py test-connection --home "$vault" --client codex
```

The second command **should fail** after disconnection. Existing generated servers check the grant before returning new results. Restart the client to clear stale tool listings. A changed configuration stays on disk for manual inspection. Disconnect cannot recall excerpts, transcripts or provider logs.

## Recovery and removal

- For a missing picker, paste the path. If interrupted after setup created `state.json`, use `review`. If a source moved or the file set is incomplete, use `refresh`. Check available storage for extracted text, indexes, staging and earlier snapshots. A second writer must wait for the first to exit.
- If the package fails verification, extract a clean trusted copy. A source checkout with no manifest warns and has no package integrity check. Recreate client connections after moving the software or interpreter.
- Back up only the approved snapshot and any separately authorized originals in protected storage. In the private `state.json`, `current` names the active folder under `snapshots` only when `pending` is false. The `owner` value is the anonymous ID for manual verification and [restore](../START_HERE.md). Never restore an installation over a live one, or copy grants, state or client projects from a backup. Restored snapshots are standalone. Check current permissions and rebuild with renewed review before any connection.
- Preview removal with `python -I -B -X utf8 builder.py remove --home "$vault" --dry-run`. This command never deletes an archive. Disconnect every client, close sessions, inspect the listed directories and decide which backups to retain. Remove the private installation manually only after checking its contents. Check old client directories, temporary files left by crashes, backups, provider logs and system trash separately. The builder never deletes original exports.

## Scripted synthetic trials

`setup`, `review` and `refresh` accept `--counts-only` for terminal automation. It suppresses titles, dates, previews and the picker. Answers still come from standard input. Use invented files and known row order for scripted approvals. Never blindly approve row numbers in private exports. For an executable example with paths containing spaces and Unicode see [the guided tests](../tests/test_guided.py).
