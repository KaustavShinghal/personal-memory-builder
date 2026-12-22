# Capability reference

Personal Memory Builder 1.0.0 · Apache-2.0 · stdio

Python 3.11+ with SQLite 3.35+, FTS5 and JSON. No network required by local core. A connected client can transmit retrieved excerpts.

Test context: Windows 11 x64, Python 3.12.14, SQLite 3.53.1, synthetic data.
See [observed results and limitations](RESULTS.md). Each test is a synthetic check. The catalog marks optional and excluded features separately.

| Feature | Status | Scope | Limit |
|---|---|---|---|
| [chatgpt](DATA_INGESTION.md) | tested | ChatGPT account JSON and ZIP shards, active path | Text only. Missing branch withheld. |
| [claude](DATA_INGESTION.md) | tested | Claude account export JSON and ZIP | Not Claude Code. Unique latest leaf is an estimate. |
| [codex](DATA_INGESTION.md) | tested | Codex rollout JSONL and ZIP | Unclear visibility, tools and intermediate work omitted. |
| [review](GUIDED.md) | tested | Explicit selection, changes, exclusions and private rebuilds | Identity needs owner confirmation. Local files are plaintext. |
| [search](RETRIEVAL.md) | tested | Local SQLite full-text search, historical questions and dated originals | Heuristics can miss relevant messages. |
| [hybrid](RETRIEVAL.md) | experimental | Optional local vector ranking over screened turns | No weights included. Encoder simulated in tests. Lexical fallback without assets. |
| [coaching](INTELLIGENCE_ENGINE.md) | tested | Reviewable claims, changing decisions, exceptions and outcomes | Requires review. English cues are approximate. |
| [mcp](MCP_SERVER.md) | tested | 23 read-only tools over local stdio | A client can access the whole approved snapshot. No remote host. |
| [clients](GUIDED.md) | Codex tested, Claude Code protocol only | Generate Codex and Claude Code project configurations | Codex CLI 0.179.0 app-server, synthetic calls only. No model turn. Claude Code application untested. A client can send excerpts to its provider. |
| [recovery](MAINTENANCE.md) | tested | Verify and restore a snapshot separately | No keys or automatic encrypted backup. Restore does not restore a client grant. |
| [enrichment](EMBEDDINGS_AND_EXTRACTION.md) | experimental | Preview and reconcile selected records offline | No submission. Tested with fictional responses only. |
| [host](DEPLOYMENT.md) | excluded | Remote ChatGPT access and unattended hosting | Requires separately secured hosting. This package has no remote server. |

## Verification commands

Run from the source folder. The optional encoder tests simulate model inference.

~~~text
python -B -X utf8 -m unittest discover -s tests -p test_adapters.py
python -B -X utf8 -m unittest discover -s tests -p test_guided.py
python -B -X utf8 -m unittest discover -s tests -p test_reader.py
python -B -X utf8 -m unittest discover -s tests -p test_coaching.py
python -B -X utf8 -m unittest discover -s tests -p test_stdio.py
python -B -X utf8 -m unittest discover -s tests -p test_pipeline.py
python -B -X utf8 -m unittest discover -s tests -p test_enrichment.py
~~~

[Machine-readable features](../capabilities.json) · [MCP schemas](tools.json) · [Tool guide](TOOLS.md)
