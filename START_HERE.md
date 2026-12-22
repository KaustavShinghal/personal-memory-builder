# Build your own private AI memory

For Personal Memory Builder 1.0.0. The local tools require a compatible Python interpreter, explicit source files, your own private storage and your review. You can stop with an offline searchable archive before choosing an assistant connection.

## 1. A safe first run

Extract this clean distribution. Work in the directory containing `builder.py`. Open a terminal and run:

```sh
python -I -B -X utf8 builder.py doctor
python -I -B -X utf8 builder.py demo
```

Use Python 3.11 or later with SQLite 3.35+, JSON functions and FTS5. If `python` starts an app store or is absent, locate an actual compatible Python installation. On some systems it is called `python3`. PowerShell can invoke a quoted absolute executable path with `&`. Keep the same interpreter throughout.

The demo is invented. Harbor had blue covers on January 1, 2025, but the owner changed them to amber on January 3. The signed proof condition survived; a passed rehearsal and failed real print have distinct sources. Orchard's approval applies to Orchard. The print quantity is unknown. The demo requires no API key.

For a visual demonstration, open [site/demo/index.html](site/demo/index.html) from the extracted directory. For a persisted demo and exact tool exercises, see [evaluation](docs/EVALUATION.md).

## 2. Review and build your export

```sh
python -I -B -X utf8 builder.py setup
```

Run this in the owner's own terminal so they can review private contents without sharing them in chat. Choose a new absolute, nonsynced private directory outside the source checkout. Select only authorized exports.

- Review the [supported format rules](docs/DATA_INGESTION.md) and [owner questions](docs/OWNER_ONBOARDING.md).
- Complete the local review. Leave other people's and ambiguous conversations held. Start with a few reviewed chats if the archive is large.
- Verify the summary and record which approved material was included. A subset is a useful first build when its coverage is described accurately.

The guided process creates a private installation and checksummed release. Try `python -I -B -X utf8 builder.py check --home <private-home> --search` in the private terminal for an offline phrase search before connecting an assistant. Replace the placeholder with the installation directory you chose. [Full guided instructions](docs/GUIDED.md) cover review, check, connection, refresh and removal.

## 3. Ask an assistant to use it

In the extracted software folder, give an assistant the [README prompt](README.md#build-a-memory-from-your-own-export). A locally executing assistant can guide the prerequisites, but private text should stay in the local review interface until the owner approves its transfer to a model.

Choose one supported local client. Guided setup creates a separate, dedicated client project. It leaves any existing code project alone. Preview the connection before approving it, using your actual absolute installation path in place of `<private-home>`. Do not type angle brackets literally.

```text
python -I -B -X utf8 builder.py connect --home <private-home> --client codex --dry-run
python -I -B -X utf8 builder.py connect --home <private-home> --client codex --approve-full
python -I -B -X utf8 builder.py test-connection --home <private-home> --client codex
```

Replace `codex` with `claude-code` for Claude Code. The connection gives that client access to the full reviewed snapshot. The protocol check cannot establish that a model will choose a tool in a real conversation. Launch the named client in the generated private project and check [the connection instructions](docs/MCP_SERVER.md) and [release results](docs/RESULTS.md).

Try a question about a current decision, then ask for the earlier version and a condition that survived. Pick an excluded or never-recorded question. Ask for the exact speaker, date and excerpt for each consequential claim.

## 4. Command-line fallback for advanced operators

This route is useful if you want explicit config, plans and individual releases instead of the guided installation. It operates on paths you control. Resolve every placeholder to an absolute path; keep private data separate from the checkout.

```text
python -I -B -X utf8 builder.py init --config <private>/owner.json
python -I -B -X utf8 builder.py inspect --config <private>/owner.json --plan <private>/plan-01.json
```

The initialized config sets `shared` true. Supply authorized source paths and review the inventory in a private editor following [identity and privacy](docs/IDENTITY_AND_PRIVACY.md). After changes to approvals, input paths or grouping, make a fresh plan. Each allow entry must bind the exact reviewed chat ID and digest. Never add blanket approvals.

With local processing approved, use the final reviewed plan and new output path. Supply the explicit owner ID created by `init`.

```text
python -I -B -X utf8 builder.py build --config <private>/owner.json --plan <private>/plan-02.json --out <private>/r1 --approve-local
python -I -B -X utf8 builder.py verify --release <private>/r1 --owner <id>
python -I -B -X utf8 builder.py ask --release <private>/r1 --owner <id> get_archive_overview
python -I -B -X utf8 builder.py ask --release <private>/r1 --owner <id> get_task_context --args -
```

For the final command, send one JSON object to standard input, then EOF, for example `{"task":"What changed in the plan?","recent_context":"Harbor covers"}` (replace invented subjects with your own). The raw CLI is an operator interface to a specified snapshot. For real client access with managed revocation, use the guided route.

## 5. Maintain and improve

If moving an earlier pilot installation to 1.0.0, use a new private installation and rebuild from approved original exports. The current snapshot format is `builder-release-v2` and earlier release directories cannot be reused directly.

Record what was indexed, what was excluded, a few independently selected questions, dated source examples, unresolved gaps, actual costs and restore results. Keep your run record private. Review [maintenance](docs/MAINTENANCE.md) before connecting more clients or refreshing. A local restore drill demonstrates read-back on this device; device-loss protection requires a separate controlled backup.

If you later want a deeper working profile, [review candidate experiences](docs/INTELLIGENCE_ENGINE.md) using original evidence and competing interpretations. Optional [embedding and extraction steps](docs/EMBEDDINGS_AND_EXTRACTION.md) have separate prerequisites. Live provider submission and remote hosting are outside the core release.

[Support](SUPPORT.md) · [Troubleshooting](docs/TROUBLESHOOTING.md) · [Evidence and tests](docs/EVALUATION.md)
