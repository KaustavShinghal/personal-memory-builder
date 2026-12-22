# Connect your local memory to an AI assistant

Personal Memory Builder 1.0.0 exposes 23 read-only tools over the Model Context Protocol (MCP) using a local standard input/output (stdio) process. Guided connections configure one Codex or Claude Code project on the owner's machine and bind it to the current approved snapshot. The process is local, but an assistant may transmit returned excerpts to its model service.

Vendor documentation was checked on December 21, 2026. The [release results](RESULTS.md) distinguish actual protocol and named-client trials. Each client below may have additional account, workspace, version or permission requirements.

| Client | Route |
|---|---|
| Codex local CLI or compatible desktop project | Guided dedicated project and stdio subprocess |
| Claude Code local terminal | Guided dedicated project and stdio subprocess |
| Claude Desktop | Example only, fictional snapshot; app-wide configuration |
| Gemini CLI | Example only, fictional snapshot; project-scoped configuration |
| ChatGPT web | Remote HTTPS or approved tunnel integration requires separate work |
| Other web assistants and always-on access | Outside this release |

## 1. Review before connecting

Finish [guided setup](GUIDED.md) in a private terminal. The grant permits the selected client to access the **entire reviewed snapshot**, including derived records. Choose a private project and account. If someone else uses the same account, they may have access to its conversations and outputs. If you need a narrower scope, a separately reviewed data installation is required.

The guided commands print the generated project path, configuration preview, approved scope, corpus counts and how to revoke the grant. Do not share these outputs publicly. Substitute your real absolute private installation directory for `<private-home>`.

## 2. Codex

Codex documents project configuration in `.codex/config.toml` for trusted projects. [Official Codex MCP configuration](https://learn.chatgpt.com/docs/extend/mcp?surface=cli).

```text
python -I -B -X utf8 builder.py connect --home <private-home> --client codex --dry-run
python -I -B -X utf8 builder.py connect --home <private-home> --client codex --approve-full
python -I -B -X utf8 builder.py test-connection --home <private-home> --client codex
```

Read the preview before the approval command. The generated configuration uses an absolute interpreter and script path, with arguments bound to the managed grant. The process verifies the grant at startup and checks revocation while serving. The generated project is outside the software and private home directories. The builder creates a new project for this connection and refuses an occupied destination.

Open a terminal at the printed project directory and start `codex`, or open this exact project in a compatible local Codex client. Review the workspace trust prompt. Use the first prompt below in a fresh session. Check installed settings if other memories are present.

To disconnect:

```text
python -I -B -X utf8 builder.py disconnect --home <private-home> --client codex
```

Exit the dedicated client session and verify no further access. Reconnect creates a new grant, so use its newly printed project path. If a configuration was edited, the revocation still applies and the modified file is left for review.

## 3. Claude Code

Claude Code documents project-scoped MCP configuration in `.mcp.json` and interactive workspace trust and server approval. [Official Claude Code MCP setup and scopes](https://code.claude.com/docs/en/mcp).

```text
python -I -B -X utf8 builder.py connect --home <private-home> --client claude-code --dry-run
python -I -B -X utf8 builder.py connect --home <private-home> --client claude-code --approve-full
python -I -B -X utf8 builder.py test-connection --home <private-home> --client claude-code
```

Review the preview. Start `claude` from the printed dedicated project directory and approve the specific server when prompted. Run `/mcp` in the session to inspect its status. Keep the generated `.mcp.json` private and outside source control. The builder's local probe exercises the stdio process. A full client invocation needs its own check.

To disconnect:

```text
python -I -B -X utf8 builder.py disconnect --home <private-home> --client claude-code
```

Close the dedicated client, then confirm access is revoked. Avoid reusing a revoked project or copying the generated launch arguments elsewhere.

## 4. Verify the tools and an actual answer

Start with a known invented release if trying a new assistant. In the fresh approved session, try:

```text
Use my local memory tools for this question. What was the earlier
Harbor cover decision, what changed by January 3, and did the
approval to print change? Cite original conversation and node IDs,
speaker and date for each claim. Distinguish rehearsals from
actual outcomes. Say if print quantity was recorded.
```

Expected from the fictional demo: blue covers and a signed-proof condition on January 1 (`harbor/h1`), an assistant report of a successful rehearsal on January 2 (`harbor/h2`), and amber covers, real-print failure and retained signed-proof requirement communicated by the owner on January 3 (`harbor/h3`). Quantity is unknown.

Then ask for the January 1 view, a direct lookup of excluded `held/p1`, and an unrelated project. The cutoff should suppress the January 3 correction in the earlier view. The excluded lookup should reveal no source. Orchard's green label approval provides no Harbor authority.

With your own archive, replace invented names and IDs with privately established examples. Verify the owner and counts, selected tool, source and dates. Start history-dependent work with the whole current request in `get_task_context`, and check originals before consequential advice. A client may choose no MCP tool for some questions.

## 5. Claude Desktop (fictional demonstration only)

The following format is documented by [the official MCP connection guide](https://modelcontextprotocol.io/docs/develop/connect-local-servers). The local Desktop configuration is app-wide, so the demonstration should contain invented data only. This release does not generate or manage a Desktop grant. For real data use a verified guided route.

Create a disposable demo release at a new absolute directory. This smoke-test route deliberately uses the raw snapshot interface.

```text
python -I -B -X utf8 builder.py demo --out <private>/practice
python -I -B -X utf8 builder.py verify --release <private>/practice --owner demo
```

Open Claude Desktop's settings, then its Developer config editor. Its configuration file is normally at:

- Windows: `%APPDATA%/Claude/claude_desktop_config.json`
- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Linux: `~/.config/Claude/claude_desktop_config.json`

Merge a unique test server into the existing `mcpServers` object after reviewing the existing config. Preserve other entries. Use absolute paths to the interpreter, software and fictional release, with examples replaced below. Never use private production paths for this guide.

```json
{
  "mcpServers": {
    "memory_demo_only": {
      "command": "D:/tools/python/python.exe",
      "args": [
        "-I", "-B", "-X", "utf8",
        "D:/tools/personal-memory-builder/builder.py",
        "serve", "--release", "D:/private/practice", "--owner", "demo"
      ]
    }
  }
}
```

Restart Desktop, verify tools and test the fictional question above. To undo, close Desktop, remove only the added `memory_demo_only` entry, restart and verify it is gone. A raw snapshot server has no managed grant, and its running process must be stopped to remove access.

## 6. Gemini CLI (fictional demonstration only)

Gemini CLI documents project settings at `.gemini/settings.json` and stdio servers under `mcpServers`. [Official Gemini CLI MCP configuration](https://geminicli.com/docs/tools/mcp-server/).

Create a fresh private disposable project and a verified fictional demo as in section 5. In the project create `.gemini/settings.json` with the same JSON structure above, using your own absolute demo paths. Gemini additionally supports a per-server `trust` field. Leave it false. Start `gemini` from the disposable project, review trust and permission prompts and check server status. Exercise the same fictional prompts and inspect the actual tool call. This is an example to try, with no managed Gemini grant or named-model guarantee.

Exit Gemini CLI when finished. Remove just the `memory_demo_only` entry and restart in the same project to confirm it is absent. Never copy a personal guided-client grant into Gemini's settings.

## 7. ChatGPT web or a remote assistant

The local stdio process does not expose an internet endpoint. Current [OpenAI connection instructions](https://developers.openai.com/plugins/deploy/connect-chatgpt) document custom MCP connections over authenticated HTTPS or a secure tunnel subject to account and workspace policies. Either route needs separate connection and security checks. A tunnel on your laptop depends on the laptop being active. Access while the laptop is off needs a separately managed always-on host.

There is no live remote server, hosted archive or ChatGPT plugin in Personal Memory Builder 1.0.0. For requirements and scope, see [deployment](DEPLOYMENT.md). Never forward an unauthenticated personal stdio server to the internet.

If independently experimenting with approved synthetic data, remove the connection from the client, revoke its service credentials, stop the tunnel or host and verify access fails. A service connection can expose material to others who use the account. Review client data settings before sharing real material.

## 8. Protocol-level diagnostic

A disposable demo can be probed without an AI or client subscription. From a terminal invoke the exact interpreter and `builder.py serve --release <private>/practice --owner demo`. Silence at startup is normal. Supply newline-delimited JSON-RPC on standard input:

```jsonl
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"local-probe","version":"1"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"get_source_message","arguments":{"chat_id":"harbor","node":"h3"}}}
```

Close the input at EOF and inspect the three responses. Expect the tool catalog and a correction for the fictional lookup. Never expose these diagnostics with real source material in an issue or remote inspector.

See [tool reference](TOOLS.md), [troubleshooting](TROUBLESHOOTING.md), [results](RESULTS.md) and [maintenance](MAINTENANCE.md).
