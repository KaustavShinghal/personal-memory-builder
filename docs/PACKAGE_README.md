# Personal Memory Builder

Build private, searchable AI memory from exported ChatGPT, Claude and Codex conversations.
The local core requires no model API key and runs with Python 3.11+ and SQLite 3.35+ with FTS5.

Try the fictional example with `personal-memory-builder doctor` and `personal-memory-builder demo`.
Use `personal-memory-builder setup` in your own terminal for reviewed private exports. Keep
data and installation state in a private nonsynced folder. Approve each assistant connection
separately and follow the project documentation before enabling it. An assistant provider
may receive excerpts when its model uses connected tools.

The optional semantic-search extra supplies local encoder libraries. It requires separately
supplied compatible model assets and validation. The standard keyword mode needs no model.

The `serve-demo` argument starts a local stdio MCP server using invented examples only.
It creates a temporary fictional archive, checks the software manifest and removes the
temporary directory when the launch ends normally. Never point a generic registry
installation at private archives. Use the guided connection flow for your own data.

Source and setup guide: <https://github.com/KaustavShinghal/personal-memory-builder>

<!-- mcp-name: io.github.KaustavShinghal/personal-memory-builder -->
