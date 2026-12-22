# Personal Memory Builder

Turn exported **ChatGPT, Claude and Codex** conversations into a private, searchable memory. Connect a local AI assistant through the Model Context Protocol (MCP) and trace an answer back to the message that changed it.

**Can I send Harbor to print?** The assistant said yes after a rehearsal. The owner reported that the real print failed, changed the cover from blue to amber and kept one condition. **Wait for a signed proof.** [Inspect the three fictional messages](examples/conversations.json).

**[Try the fictional demo](#try-it-without-sharing-your-chats) · [Build your own with an AI](START_HERE.md) · [Check supported exports](docs/DATA_INGESTION.md)**

**Local first.** No API key required. Use Python 3.11+ to run `python -I -B -X utf8 builder.py demo`. Your index is plaintext. You choose which chats to include. A connected client can read the whole approved snapshot and send excerpts to its model provider. Always-on access from ChatGPT web requires separate hosting.

[![Harbor replay showing the decision, sources and correction](docs/harbor-demo.png)](#try-it-without-sharing-your-chats)

## Try it without sharing your chats

Download or clone a clean copy of this repository, extract it outside any existing memory project, and open [site/demo/index.html](site/demo/index.html) in your browser. The demo is fictional and requires neither an account nor uploads. It shows the earlier decision, the later correction, the condition that survived and a question with insufficient evidence. The [documentation site](site/index.html) also works locally.

See the retrieval software in action from a terminal in the extracted folder. Use Python 3.11+ with SQLite 3.35+ and FTS5.

```sh
python -I -B -X utf8 builder.py doctor
python -I -B -X utf8 builder.py demo
```

The first command checks the interpreter and database requirements. The second builds an invented example in a temporary directory. See [the evaluation guide](docs/EVALUATION.md) to replay the checks.

If the example helps you recover a decision, consider starring the repository so you can find it again.

## Build a memory from your own export

Run the guided setup in a private local terminal. You can choose where the database lives, select source files, review conversations and exclude sensitive or ambiguous material before building.

```sh
python -I -B -X utf8 builder.py setup
```

Or open the extracted folder with an assistant that can run commands on your computer. Give it this prompt.

```text
Read AGENTS.md and START_HERE.md in this folder. Show me the
fictional demo first. Then guide me through building a private
memory from exports I select. Keep originals read-only and data
outside the project. Let me review shared accounts and exclusions
locally before indexing. Help me check a current decision, its
earlier version, an exception and an unknown. Connect only the
client I choose and confirm the scope. Show me how to refresh,
disconnect and restore. Ask before exposing private text to a
model provider, spending money or deploying anything.
```

You can use the local command-line tools without an AI. [First run and manual fallback](START_HERE.md) · [Guided setup](docs/GUIDED.md) · [Troubleshoot Python or connection errors](docs/TROUBLESHOOTING.md)

## Choose the right inputs and assistant

| What you have or want | Support |
|---|---|
| ChatGPT account export | Supported conversation ZIP or JSON formats |
| Claude account export | Supported conversation ZIP or JSON formats |
| Codex session rollouts | Supported rollout JSONL or ZIP containing JSONL records |
| Gemini, Claude Code local transcripts, email or all attachments | No native import in this release |
| Local assistant with Model Context Protocol (MCP) | Read-only stdio tools. Guided setup creates a fresh, dedicated Codex or Claude Code project. It never modifies an existing project. |
| Claude Desktop or Gemini CLI | Manual configuration examples for fictional data, separate client verification needed |
| ChatGPT web, Claude web or any always-on hosted memory | Requires a separate authenticated remote connection. Deployment is outside this release |

See [all format and branch rules](docs/DATA_INGESTION.md), [client support and connection instructions](docs/MCP_SERVER.md) and the [versioned capability reference](docs/CAPABILITIES.md). An export format and an assistant connection are separate capabilities.

## What happens to your data?

![Local processing and assistant trust boundary](site/assets/architecture.svg)

1. Select the original files. The importer normalizes supported dialogue and prepares a private inventory to review.
2. Approve eligible conversations. Inspect shared-account material yourself. Held conversations stay out of the searchable database.
3. Build and verify a local SQLite snapshot, with text search, dated message references, project grouping and provisional evidence. Optional local semantic or reviewed material has additional prerequisites.
4. Use the CLI or connect a read-only MCP client to the approved snapshot. The client can interpret the returned evidence or ask for the original message.

The export, inventory, database and local restore are sensitive plaintext unless you protect them with your OS or encrypted storage. Keep them outside the repository and out of synced folders. With MCP, approved excerpts can cross the boundary into the connected assistant's conversation and provider. A withdrawal stops future access through the managed connection after revocation. It cannot erase a prior recipient's copy.

[Data and identity policy](docs/IDENTITY_AND_PRIVACY.md) · [Architecture](docs/ARCHITECTURE.md) · [Local vs remote](docs/DEPLOYMENT.md)

## Questions your assistant can investigate

| What you want to know | Where to start |
|---|---|
| What did I say or decide before a given date? | `search_history`, `get_source_message`, `read_conversation` |
| What did I change, and which conditions survived? | `get_task_context`, followed by original messages and decision history |
| Did the recommendation actually work? | `trace_advice`, then check the dated owner's report and later evidence |
| What am I missing across projects? | `get_task_context` with the current request and the immediately preceding subjects |
| Which habits or experiences should influence today's choice? | `get_development_profile` and original evidence with counterexamples. Reviewed interpretations require owner input |

The Model Context Protocol (MCP) exposes read-only retrieval and evidence tools. Your assistant supplies the reasoning. A search hit alone cannot establish the whole decision, and an archive can miss important history. Ask for the original speaker, date and passage when the answer matters.

[Retrieval guide](docs/RETRIEVAL.md) · [All tools](docs/TOOLS.md) · [Build a reviewed personal profile](docs/INTELLIGENCE_ENGINE.md)

## Evidence and research

The [release results](docs/RESULTS.md) identify tested environments, offline checks, synthetic retrieval results, failures and unavailable tests. [Reproduce an evaluation](docs/EVALUATION.md) with your own private expectations and independently selected messages.

The project's research asks whether finding the right conversation is enough to answer a changing decision. In a separate single-owner preprint, the task brief reached the intended conversation in 33 of 36 decision questions, while only 15 contained every designated message. The study examined a historical system (v0.14.1) and used model-based answers and grading. It does not measure this release's accuracy or establish general coaching quality. [Read the paper and replication companion](research/README.md).

## Keep it useful

After exporting new conversations, use `python -I -B -X utf8 builder.py refresh --home <private-home>` with your actual private installation path in place of the placeholder. It reviews a complete replacement snapshot and revokes prior guided connections before changing scope. Recheck a known correction and an excluded message before granting access to the new release.

[Refresh, disconnect and restore](docs/MAINTENANCE.md) · [Client setup](docs/MCP_SERVER.md) · [Support](SUPPORT.md)

Personal Memory Builder 1.0.0 · [Python packaging](docs/PACKAGING.md) · [Changelog](CHANGELOG.md) · [Apache-2.0 license](LICENSE) · [Cite the project](CITATION.cff) · [Contributing](CONTRIBUTING.md) · [Security reports](SECURITY.md)
