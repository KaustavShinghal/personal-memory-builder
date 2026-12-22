"""Replay the two fictional archives and render static documentation.

    python -I -B -X utf8 tools/build_site.py --check
    python -I -B -X utf8 tools/build_site.py --trace
    python -I -B -X utf8 tools/build_site.py --out ABS_NEW_DIR --base-url HTTPS_BASE
    python -I -B -X utf8 tools/build_site.py --out ABS_NEW_DIR --base-url HTTPS_BASE --repo-url GITHUB_URL --ref v1.0.0

Default output is the bundled site/ with relative links, usable over file://.
For hosting, serve only the new output directory. Set the host's 404 document
to 404.html. Repository links require a real, separately verified destination.
"""
from argparse import ArgumentParser
from contextlib import closing
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
sys.path.insert(0, str(ROOT))
import builder
import evaluate
from intake import plan_for

NAME = "Personal Memory Builder"
VERSION = builder.VERSION
RUN = "python -I -B -X utf8 "
REPLAY = RUN + "tools/build_site.py --trace"
CORE = RUN + "builder.py "
ASSETS = ("memory.svg", "font.css", "OFL.txt", "architecture.svg", "harbor.svg", "mark.svg", "social.png", "site.css", "site.js")
CHECK = builder.check


def record(db, name, args):
    result = builder.mcp.call_tool(db, name, args)
    messages = {}
    for row in evaluate.sources(result):
        ref = f"{row['chat_id']}/{row['node']}"
        messages.setdefault(ref, {k: row[k] for k in ("date", "role", "text")})
    return dict(tool=name, arguments=args, evidence=messages)


def replay():
    """Only project allowlisted source fields. Never serialize database metadata."""
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        harbor = root / "harbor"
        builder.demo(harbor)
        with closing(builder.open_release(harbor, "demo")) as db:
            cases = builder.read_json(ROOT / "examples/checks.json")
            result = evaluate.test_cases(db, cases)
            CHECK(result["cases"] == result["passed"] and result["cases"] == 8,
                  "Recheck Harbor before rendering the site")
            calls = {label: record(db, cases[i]["tool"], cases[i]["args"])
                     for i, label in enumerate(("current", "original", "thread", "neighbors"))}
            calls["terms"] = record(db, "search_history", {"query": "Harbor", "role": "user"})
            score = {"passed": result["passed"], "total": len(cases),
                     "assertions": sum(case["checks"] for case in result["results"])}
        source = root / "conversations.json"
        shutil.copyfile(ROOT / "examples/site-bindery.json", source)
        config, plan, binder = root / "owner.json", root / "plan.json", root / "bindery"
        builder.save(config, dict(format="builder-config-v1", owner="demo", shared=False,
                                  exclude=["jetty"], sources=[dict(platform="chatgpt", path=str(source))]))
        builder.save(plan, plan_for(config)[1])
        builder.build(config, plan, binder)
        with closing(builder.open_release(binder, "demo")) as db:
            calls["bindery"] = record(db, "read_conversation", {"chat_id": "fulmar", "center_node": "f2"})
            calls["other"] = record(db, "get_source_message", {"chat_id": "anchor", "node": "a1"})
            denied = dict(chat_id="jetty", node="j1", include_alternate=True)
            CHECK(builder.mcp.call_tool(db, "get_source_message", denied) is None, "Unexpected held result")
            calls["held"] = dict(tool="get_source_message", arguments=denied, result=None)
        for key, refs in {"current": ["harbor/h3"], "original": ["harbor/h1"],
                          "thread": ["harbor/h1", "harbor/h2", "harbor/h3"],
                          "neighbors": ["harbor/h3", "orchard/o1"], "terms": ["harbor/h1", "harbor/h3"],
                          "bindery": ["fulmar/f1", "fulmar/f2", "fulmar/f3"], "other": ["anchor/a1"]}.items():
            CHECK(set(refs) <= calls[key]["evidence"].keys(), f"Missing source for {key}")
        CHECK(set(calls["original"]["evidence"]) == {"harbor/h1"}, "Unexpected cutoff result")
        return dict(version=VERSION, harbor=score, calls=calls)


PAGES = {
    "": ("Local AI memory from ChatGPT, Claude and Codex exports",
         "Search past AI chats on your computer, trace a changed decision to its source and optionally connect a read-only MCP client. Try the demo without uploading files."),
    "demo": ("Trace a changed decision to the original AI chat",
             "Compare what an assistant suggested with what the owner decided. Inspect dated messages in a fictional chat archive without an account or upload."),
    "quickstart": ("Build a local AI memory without an API key",
                   "Try a fictional archive, review your own exports and verify a message in offline search before connecting any AI assistant."),
    "import": ("Search ChatGPT and Claude exports together",
               "Combine two fictional exports in one local index. Check the original dates, verify a held chat stays out and learn which formats work."),
    "privacy": ("What stays on my computer?",
                "See what local search stores, how much a connected AI assistant can read and what disconnecting cannot erase."),
    "mcp": ("Connect Codex to chat history with MCP",
            "Import a fictional Codex session, preview a read-only MCP connection, check a dated source and verify that access ends after disconnecting."),
    "decisions": ("Which instructions still apply?",
                  "Trace a changed decision across dated AI chat messages. Separate advice from the outcome and check which project received approval."),
    "evaluation": ("Check the evidence", "Reproduce the retrieval tests and look for gaps in an assistant’s answer."),
    "research": ("What does the research show?", "Separate a single-owner preprint from the tests in this release."),
    "troubleshooting": ("Troubleshoot a local build", "Diagnose missing messages, connection issues and stale releases."),
    "guide": ("Field guide", "Find a local setup step, source format, privacy control or evidence check."),
    "404": ("Page unavailable", "Return to the guide or open the fictional demo."),
}
GUIDES = list(PAGES)[2:-2]


def command(text):
    return f'<pre><code>{escape(text)}</code></pre>'


def stamp(text):
    return f'<span class="label">{text}</span>'


def link(href, text, style=""):
    return f'<a class="{style}" href="{escape(href)}">{text}</a>'


def nav(route, title=None, style=""):
    return link(f"@/{route + '/' if route else ''}index.html", title or PAGES[route][0], style)


def chapter_list(search=False):
    control = """<div class="filter" hidden><label for="q">Search the guide</label>
    <input id="q" type="search" placeholder="Try ZIP, privacy, restore…" autocomplete="off">
    <span id="matches" role="status"></span></div>""" if search else ""
    return control + '<div class="directory">' + "".join(
        f'<a href="@/{key}/index.html" data-page="{key}"><span class="label">{key}</span>'
        f'<strong>{PAGES[key][0]}</strong><span>{PAGES[key][1]}</span></a>'
        for i, key in enumerate(GUIDES, 1)) + '</div>'


def home():
    messages = TRACE["calls"]["thread"]["evidence"]
    states = [
        ("h1", "Jan 1", "Blue covers", "The owner chose blue covers. Printing still needs a signed proof."),
        ("h2", "Jan 2", "Rehearsal", "The assistant suggested printing. The rehearsal alone doesn’t clear the order."),
        ("h3", "Jan 3", "Correction", "The cover changed to amber. The real print failed. A signed proof is still required.")
    ]
    switches = "".join(f'<button type="button" data-state="{key}" aria-pressed="{str(key=="h3").lower()}">{date}<span>{title}</span></button>'
                       for key, date, title, _ in states)
    panes = ""
    for key, date, title, text in states:
        msg = messages["harbor/"+key]
        who = "Owner" if msg["role"] == "user" else "Assistant"
        panes += f"""<div data-record="{key}"><div class="excerpt"><p>{who} · {date}, 2025</p>
          <blockquote>“{escape(msg["text"])}”</blockquote>
          {link("@/demo/index.html#latest-"+key, "View original message")}</div>
          <div class="meaning"><strong>{title}</strong><p>{text}</p></div></div>"""
    score = TRACE["harbor"]
    return f"""<section class="hero wrap">
    <div class="pitch">
    <h1>One memory for<br>your AI chats.</h1>
    <p>Search your ChatGPT, Claude and Codex exports together on your computer. See when a decision changed and open the message that proves it.</p>
    <div class="buttons">{nav('demo', '<span class="play" aria-hidden="true"></span>Try the demo', 'button')}{nav('quickstart', 'Set up locally', 'button outline')}</div>
    </div>
    <figure><img src="@/assets/memory.svg" width="680" height="630" alt=""></figure></section>
    <section class="wrap strip" aria-label="Local software requirements">
    <div><svg viewBox="0 0 24 24"><path d="M3 4h18v13H3zM1 20h22"/></svg>Runs offline</div>
    <div><svg viewBox="0 0 24 24"><circle cx="16" cy="8" r="5"/><path d="m12 12-9 9m3-3 3 3m0-6 3 3"/></svg>No API key required</div>
    <div><svg viewBox="0 0 24 24"><path d="m8 6-6 6 6 6m8-12 6 6-6 6M14 3l-4 18"/></svg>Python 3.11+</div>
    <div><svg viewBox="0 0 24 24"><path d="M6 3v13m12-7q0 6-12 6"/><circle cx="6" cy="5" r="3" fill="white"/><circle cx="6" cy="19" r="3"/><circle cx="18" cy="6" r="3"/></svg>Apache 2.0 license</div>
    </section>
    <section class="wrap story">
    <div class="intro"><h2>What changed<br>since last time?</h2>
    <p>Follow a fictional print order across three messages. See why the assistant wanted to print and {nav('decisions','which condition still holds')}.</p></div>
    <div class="timeline">
    <div class="controls" role="group" aria-label="Harbor messages" hidden>{switches}</div>
    <div aria-live="polite">{panes}</div></div></section>
    <section class="dark"><div class="wrap split">
    <div><h2>Keep control of<br>your archive.</h2>
    <p>Review conversations before indexing. Leave out shared chats, sensitive topics and anything you’re unsure about.</p>{nav('privacy','Read the privacy guide')}</div>
    <dl><dt>On your computer</dt><dd>Local search runs on a plaintext SQLite index. Protect your folder and backups with device encryption.</dd>
    <dt>With an assistant</dt><dd>A connected client can read the entire approved archive and send excerpts to its model provider. Connect only a client you trust.</dd></dl></div></section>
    <section class="wrap split formats"><div><h2>Bring your<br>conversations.</h2><p>Start with a copy of your export. The importer reads supported text and leaves the originals alone.</p>{nav("import","Check your export format")}</div>
    <dl><dt>ChatGPT</dt><dd>Conversation JSON or export ZIP</dd>
    <dt>Claude</dt><dd>Account conversation JSON or ZIP</dd>
    <dt>Codex</dt><dd>Local session JSONL or ZIP</dd></dl></section>
    <section class="wrap split tools"><div><h2>Give an assistant<br>the evidence.</h2>
    <p>Connect a compatible local client over MCP. Its {TOOLS} read-only tools can find a decision, read the surrounding replies and check the source.</p>
    {nav('mcp', 'See how to connect')}</div>
    <div class="sequence"><div>Find the relevant project<code>get_task_context</code></div>
    <div>Follow the discussion<code>read_conversation</code></div>
    <div>Verify the exact words<code>get_source_message</code></div></div></section>
    <section class="wrap split checks"><div><h2>Check the results<br>yourself.</h2>
    <p>Replay the fictional Harbor tests, including a withheld conversation and a date cutoff. These checks measure retrieval on this example. Accuracy on your archive can vary.</p>
    {nav('evaluation','Reproduce the checks')}</div>
    <div class="metric"><strong>{score["passed"]} <span>/ {score["total"]}</span></strong><p>Harbor cases passed · {score["assertions"]} assertions</p></div></section>
    <section class="wrap faq"><h2>Before you start</h2>
    <details><summary>Where should I start?</summary>
    <p>Just exploring? {nav("demo","Try the fictional demo")} with no upload or account. Already have an export? {nav("import","Check your files")} before {nav("quickstart","setting up local search")}. Want an assistant to use your reviewed archive? {nav("mcp","Preview an MCP connection")} first.</p></details>
    <details><summary>Can I use this with ChatGPT on the web?</summary>
    <p>You can import a ChatGPT export. The web app needs a hosted connection to query it directly. This release runs locally. The {nav("mcp","connection guide")} covers Codex and Claude Code projects.</p></details>
    <details><summary>What happens when I add new chats?</summary>
    <p>New chats stay out until you refresh the archive. Review the updated export, build a fresh snapshot and check one new message and one exclusion before reconnecting.</p></details>
    <details><summary>Can I remove a conversation later?</summary>
    <p>Yes. Disconnect your clients, exclude the conversation and rebuild. Verify that the message is gone from search. Check older copies, backups and provider histories separately.</p></details>
    <details><summary>Does the browser demo read my files?</summary>
    <p>No. The demo replays fictional messages bundled with this site. To start with your own files, use the {nav("quickstart","local setup guide")}.</p></details>
    </section>
    <section class="start"><div class="wrap"><h2>Try it with fictional chats.</h2>
    <p>Open the {nav("demo","browser demo")} or run this command from the extracted source folder.</p>
    {command(CORE+'demo')}
    <div class="buttons">{nav("quickstart","Get started","button")}{nav("guide","Browse the guide","button outline")}</div></div></section>"""





def card(group, ref, key):
    msg = TRACE["calls"][key]["evidence"][ref]
    actor = "Owner" if msg["role"] == "user" else "Assistant"
    return f"""<article class="source" id="{group}-{ref.split('/')[1]}" tabindex="-1">
    <header><strong>{actor}</strong><time>{msg["date"]}</time><a href="#{group}-{ref.split('/')[1]}">{ref}</a></header>
    <blockquote>{escape(msg["text"])}</blockquote></article>"""


def scene(group, tag, title, color, answer, claims, notes, cards, queries):
    rows = "".join(f'<a href="#{group}-{node}" class="claim">{claim}<span>↗ {node}</span></a>'
                   for claim, node in claims)
    refs = "".join(card(group, *item) for item in cards)
    evidence = "".join(f'<li><code>{TRACE["calls"][key]["tool"]}</code> · '
                       f'{escape(json.dumps(TRACE["calls"][key]["arguments"], ensure_ascii=False))}'
                       '</li>' for key in queries)
    return f"""<section data-scene="{group}" aria-label="{tag}">
    <div class="layout">
    <div class="cover {color}" aria-hidden="true"><small>FIELD NOTES &nbsp; / &nbsp; 2025</small>
    <b>{title}</b><img alt="" src="@/assets/harbor.svg"><small>THE COASTAL SERIES</small></div>
    <div class="answer">{stamp(tag)}<h2>{answer}</h2>
    <div class="claims">{rows}</div>{notes}</div>
    <div class="evidence">{stamp("Original messages &nbsp; · &nbsp; UTC")}{refs}</div>
    </div><details><summary>How it worked</summary><p>During the site build, Python screened the fictional export and queried a local SQLite index through the same functions that serve MCP requests. This page replays selected fields. Open the {link("@/trace.json","recorded retrieval results")} for exact arguments and excerpts.</p>
    <ul>{evidence}</ul><p>To rerun every call, use the project root and Python 3.11+ with SQLite FTS5.</p>{command(REPLAY)}</details></section>"""


def demo():
    scenes = {
        "latest": ("03 Jan · Correction", scene("latest", "03 Jan 2025 &nbsp; / &nbsp; Correction", "Harbor", "amber",
            "Wait for a signed proof.", [("Blue changed to amber", "h3"), ("Signed proof still required", "h1"),
            ("The rehearsal passed", "h2"), ("The real print failed", "h3")],
            "<p>Neither the print quantity nor a signed proof is confirmed.</p>",
            [(f"harbor/h{i}", "thread") for i in (1, 2, 3)], ["current", "thread"])),
        "first": ("01 Jan · Original", scene("first", "01 Jan 2025 &nbsp; / &nbsp; Original", "Harbor", "blue",
            "Wait for a signed proof.", [("Blue covers selected", "h1"), ("Signed proof required", "h1")],
            "<p>As of January 1, there is no print result or confirmed quantity.</p>",
            [("harbor/h1", "original")], ["original"])),
        "compare": ("Compare Orchard", scene("compare", "05 Jan 2025 &nbsp; / &nbsp; Comparison", "Orchard", "green",
            "Only Orchard has approval.", [("Green labels for Orchard", "o1"), ("Harbor still needs proof", "h3")],
            "<p>The projects have different approvals. Keep the amber Harbor covers on hold.</p>",
            [("harbor/h3", "neighbors"), ("orchard/o1", "neighbors")], ["neighbors"])),
        "more": ("Another case", scene("more", "05 Feb 2025 &nbsp; / &nbsp; Fulmar", "Fulmar", "red",
            "Confirm the editor’s sign-off.", [("Two editors originally", "f1"), ("One now, stitched spine", "f2"),
            ("Who said it was ready?", "f3"), ("Anchor has its own sign-off", "a1")],
            """<p>Ask which editor approved Fulmar. “They” leaves the sign-off unclear.</p>
            <details><summary>Look up Jetty</summary><p>No source returned. This chat was withheld from the index.</p></details>""",
            [(f"fulmar/f{i}", "bindery") for i in (1, 2, 3)] + [("anchor/a1", "other")],
            ["bindery", "other", "held"])),
    }
    toggles = "".join(f'<button type="button" data-choice="{k}">{scenes[k][0]}</button>'
                      for k in ("first", "latest", "compare", "more"))
    return f"""<div class="wrap demo">
    {stamp("Fictional replay &nbsp; / &nbsp; No upload or account")}
    <h1>Can I send Harbor to print?</h1>
    <p>Select a claim to read its source. Compare the original plan with the correction. These answers illustrate recorded tool results.</p>
    <div class="switcher" hidden><div role="group" aria-label="Choose a case">{toggles}</div>
    <button type="button" id="reset">↺ Reset</button></div>
    <div role="status" class="sr" id="announce"></div>
    {''.join(item[1] for item in scenes.values())}
    <div class="buttons">{nav('quickstart','Try on my computer','button')}
    {nav('evaluation','Reproduce the checks')}{source('examples/conversations.json','Inspect the Harbor example')}</div>
    {link(REPO, 'Star the project on GitHub if the demo helped', 'buttons') if REPO else ''}</div>"""


def source(path, label):
    return link(f"{REPO}/blob/{REF}/{path}", label) if REPO else ""


def download():
    if not REPO:
        return "<p>Use the extracted source folder that contains this site.</p>"
    # Documentation can track a newer commit while the ZIP and checksum stay paired.
    base = f"{REPO}/releases/download/v{VERSION}/"
    filename = f"personal-memory-builder-{VERSION}.zip"
    return f"""<p class="buttons">{link(base+filename, 'Download v'+VERSION+' ZIP', 'button')}
    {link(base+'SHA256SUMS.txt', 'Checksums')}{link(REPO+'/releases/tag/v'+VERSION, 'Release notes')}</p>
    <details><summary>How to verify the ZIP before opening it</summary>
    <p>Open a terminal in the download folder and run the command for your system. Compare the full hash with the line for <code>{filename}</code> in the checksums, ignoring capitalization. Stop if they differ. GitHub’s automatic source archives have different hashes.</p>
    <p>Windows PowerShell</p>{command('Get-FileHash -Algorithm SHA256 '+filename+' | Select-Object -ExpandProperty Hash')}
    <p>macOS</p>{command('shasum -a 256 '+filename)}
    <p>Linux</p>{command('sha256sum '+filename)}</details>
    <p>Extract the ZIP into a new folder. Keep your chat exports separate.</p>
    {wheel_demo()}"""


def wheel_demo():
    # The published binary is tied to this version and upstream release only.
    if VERSION != "1.0.0" or REPO != "https://github.com/KaustavShinghal/personal-memory-builder":
        return ""
    wheel = f"{REPO}/releases/download/v{VERSION}/personal_memory_builder-{VERSION}-py3-none-any.whl"
    checksum = "281eb1efc32d8fe748a776090a9e90adc44a308fecb1fae0788ef940bc9be57c"
    invocation = f'uvx --no-index --from "{wheel}#sha256={checksum}" personal-memory-builder demo'
    return f"""<details><summary>Already use uv? Run just the example in one command</summary>
    <p>This downloads the {link(wheel, "Python wheel")} from GitHub and runs a temporary fictional example. It requires Python 3.11+ with SQLite FTS5. Use the extracted ZIP for the setup and connection steps below.</p>
    {command(invocation)}</details>"""


def field_notes():
    envelope = [{"uuid": "mail", "name": "Envelopes", "chat_messages": [{
        "uuid": "m1", "sender": "human", "created_at": "2025-01-04T09:00:00Z",
        "text": "For Harbor use a kraft envelope. Wait for a signed proof."
    }]}]
    rollout = [
        {"type": "session_meta", "payload": {"id": "layout"}},
        {"type": "event_msg", "timestamp": "2025-01-06T10:00:00Z",
         "payload": {"type": "user_message", "message": "Harbor needs a margin test before the next rehearsal."}}
    ]
    rollout_text = "\n".join(json.dumps(item, separators=(",", ":")) for item in rollout)
    score = TRACE["harbor"]
    quote = escape(TRACE["calls"]["thread"]["evidence"]["harbor/h3"]["text"])
    cases = f'{score["passed"]} of {score["total"]} cases passed across {score["assertions"]} assertions'
    return {
        "quickstart": f"""<p>Start with the {nav("demo","fictional Harbor archive")}. You can run the example and search your own chats offline without a model download or paid service.</p>
        {download()}
        <h2>1. Check Python</h2>
        <p>Open a terminal in the folder containing <code>builder.py</code>. On Windows, right-click inside the folder and choose <strong>Open in Terminal</strong> if available. On macOS or Linux, try <code>python3</code> in place of <code>python</code> throughout this guide.</p>
        <p>Use Python 3.11 or later with SQLite 3.35+, JSON and FTS5. Run this first command to check your installation.</p>
        {command(CORE+'doctor')}
        <p>Check for <code>"fts5": true</code> and {TOOLS} tools. If this fails, {nav("troubleshooting","check the interpreter")} first.</p>
        <h2>2. Recover a correction</h2>{command(CORE+'demo')}
        <p>Look for Harbor and a reference to <code>h3</code>. Open the {nav('demo','fictional replay')} and compare the earlier instruction. Here is the original correction.</p>
        <blockquote>“{quote}”</blockquote>
        <h2>3. Review your own files</h2>
        <p>You can stop after the demo. To search your own conversations, use a private terminal. Keep exports and results out of assistant chats. The local index is readable text. Check the {nav("privacy","privacy guide")} before starting.</p>
        <p>Enter an absolute path for a new folder inside an existing private directory, outside the project and synced folders. Let setup create the new folder. For each {nav("import","authorized export")}, choose a service and select its file. Press Enter at the next service prompt when you’re done adding files.</p>
        {command(CORE+'setup')}
        <p>Follow the local prompts. The first inventory starts with no approvals. Use <code>v 1</code> to inspect the first row. If it belongs to this owner and the whole chat can be included, use <code>a 1</code>. Hold uncertain chats. Press <code>b</code> to check totals, then type <code>build</code> only when ready.</p>
        <h2>4. Verify a source</h2><p>Replace <code>PRIVATE_HOME</code> with the absolute path you chose.</p>
        {command(CORE+'check --home "PRIVATE_HOME" --search')}
        <p>Type an exact phrase from one of your approved messages. Check the speaker, date and wording. Try a unique phrase from a withheld chat and confirm it stays out. Local search works on its own. {nav('mcp','Connecting a client')} gives it access to the entire approved snapshot.</p>
        <h2>Working with an assistant?</h2>
        <p>Use this prompt only in a tool you trust to run local commands. An assistant with file access may see more than its memory connection exposes.</p>
        {command('Read START_HERE.md. Run doctor and the fictional demo. Show the dated Harbor correction and explain what still needs approval. Stop before opening my files or connecting a client.')}""",

        "import": f"""<p>Choose both files in one local setup. Keep one owner per index. You can search the approved messages across services and still see where each one came from.</p>
        <h2>Try two fictional exports</h2>
        <p>What materials does Harbor need? The cover choice lives in ChatGPT. A separate Claude conversation adds the envelope. Try recovering both without an API key or a real account.</p>
        <p>Follow the {nav("quickstart","download and Python checks")}. In a separate folder, make a ZIP called <code>chatgpt.zip</code> with a single file named <code>conversations.json</code> at its root. Copy the file from <code>examples</code> and leave the enclosing folder out of the ZIP. Alternatively, copy the JSON into your input folder and select it directly.</p>
        <p>Save this second sample as a plain UTF-8 file named <code>claude.json</code> alongside the ZIP.</p>
        {command(json.dumps(envelope, indent=2))}
        <p>Run this from the folder containing <code>builder.py</code>. Name a new folder inside an existing private directory outside the software and input folders. Use its absolute path and let setup create it. Leave the client blank.</p>
        {command(CORE+'setup')}
        <p>Choose <code>chatgpt</code> and the ZIP, then <code>claude</code> and the JSON. Press Enter at the next format prompt. Expect four conversations, six messages and zero approvals.</p>
        <p>Type <code>t</code> to show titles. Use <code>v 1</code> to read a row and <code>a 1</code> to approve it, replacing 1 with its displayed number each time. Approve only Harbor, Orchard and Envelopes. Leave Held untouched. Type <code>b</code> and check for three approved conversations, five eligible messages and one held chat. Type <code>build</code> if the counts match.</p>
        <h2>Check both originals</h2>
        <p>Replace <code>PRIVATE_HOME</code> with your new directory’s absolute path. Enter these phrases one at a time, then press Enter on a blank line.</p>
        {command(CORE+'check --home "PRIVATE_HOME" --search')}
        <ul><li><code>amber covers</code> returns the January 3, 2025 correction from <code>harbor/h3/0</code>.</li>
        <li><code>kraft envelope</code> returns the January 4 user message from <code>claude:mail/m1/0</code>.</li>
        <li><code>synthetic exclusion marker</code> should have no match. That phrase occurs only in Held.</li></ul>
        <p>Try <code>printing now</code>. It appears in the export, yet this search finds nothing because it checks the user’s words. The assistant made that suggestion. See {nav("decisions","why the speaker matters")}.</p>
        <h2>Use your own exports</h2>
        <p>Start a separate setup with files you have permission to process. Preserve the originals and compare the private inventory to each source. {source("docs/DATA_INGESTION.md","How to obtain and inspect an export")}</p>
        <h2>ChatGPT</h2>
        <p>Select a conversation JSON list or a ZIP containing <code>conversations.json</code> or numbered <code>conversations-*.json</code> shards. The reader follows the active branch back from <code>current_node</code>. Missing paths, hidden turns and alternate replies can account for gaps.</p>
        <h2>Claude</h2>
        <p>Use account-export conversation JSON with <code>chat_messages</code> or a ZIP containing <code>conversations.json</code>. Flat lists retain export order. For a tree without an explicit current leaf, a unique latest leaf is a heuristic. Verify it against the conversation. Local session JSONL is a different format.</p>
        <h2>Codex</h2>
        <p>Choose {nav("mcp","Codex rollout JSONL")} or a ZIP of rollouts with session metadata. Put segments for one session in the same ZIP. Missing headers, ambiguous splits, delegated sessions and replay-only forks can leave holes. Check a visible original before treating coverage as complete.</p>
        <h2>Combining exports</h2>
        <p>Start with a known dated message from each product. Check its original speaker and UTC date. Matching content across tools may be separate records. Repeated IDs within one file can be excluded. Across files, identical copies of the same platform ID count once. Resolve conflicting revisions before rebuilding.</p>
        <p>This is a text archive. Attachments, arbitrary email and native Gemini exports are outside these three readers. Review the private inventory for excluded or undated messages and shared-account content.</p>
        <p>Read {nav("privacy","what a connected assistant can access")} before sharing a snapshot.</p>""",

        "privacy": f"""<p>Offline indexing and command-line search run on your computer. The index contains readable text. Connecting an AI assistant lets it retrieve the entire approved snapshot over repeated calls. It may send excerpts to a provider. Disconnecting stops new requests through that grant, but earlier copies can remain.</p>
        <figure><a href="@/assets/architecture.svg"><img src="@/assets/architecture.svg" width="900" height="420" alt="Selected text goes through review into local SQLite. A connected MCP client could forward eligible text to its model provider."></a></figure>
        <h2>Choose how much to share</h2>
        <p>For offline use, stop after {nav("import","local phrase search")}. To share only one project with a client, build a separate snapshot and approve only that project’s conversations. An MCP search filter limits one query. A client can ask another question.</p>
        <p>Read-only access prevents edits through the memory tools. An assistant with separate file or terminal access may still reach other data. Check its permissions, the account’s other users and the provider’s retention settings before you {nav("mcp","enable a connection")}.</p>
        <h2>Keep a private copy</h2>
        <p>The SQLite files, reports and backups can contain readable personal text. Use a restricted, non-synced folder and device encryption. Review permissions separately for backups. Local processing by itself cannot protect against someone who can open your files.</p>
        <h2>Shared export?</h2>
        <p>Hold uncertain conversations. Confirm authorship one conversation at a time and exclude anything outside scope. Automatic screening can miss private content. Disconnect readers before withdrawing a source. Rebuild, verify a denied lookup and check any earlier copies or provider histories separately.</p>
        <h2>What costs money?</h2>
        <p>No paid API is required for the local core. You supply the hardware and storage. Model subscriptions, optional external processing, hosting and backups can have separate costs. Staging excerpts for upload creates another sensitive copy. Obtain approval for the provider, content, retention and budget first.</p>
        <h2>Try a withheld lookup</h2><p>Run this in the source folder with Python 3.11+ and SQLite FTS5. It uses only the fictional fixtures.</p>
        {command(REPLAY)}<p>Look for <code>held</code> with <code>"result": null</code>. This checks a synthetic exclusion. Your own review still matters.</p>""",

        "mcp": f"""<p>Importing a Codex session lets you search its history locally. Connecting Codex through the Model Context Protocol (MCP) is a separate choice. It gives a client read-only access to your whole approved snapshot, including chats from other services.</p>
        <h2>1. Try a Codex session offline</h2>
        <p>Already have a {nav("quickstart","verified snapshot")}? Skip to step 2. Otherwise save these two fictional records as <code>rollout-sample.jsonl</code> in a separate folder. Use UTF-8 plain text with one JSON object per line.</p>
        {command(rollout_text)}
        <p>In the extracted software folder, run setup. Enter the absolute path of a new folder under an existing private directory. Let setup create the folder. Leave the client blank, enter <code>codex</code>, select the sample and press Enter at the next format prompt.</p>
        {command(CORE+'setup')}
        <p>Use <code>v 1</code> to check the one message. If it matches, enter <code>a 1</code>, then <code>b</code> and <code>build</code>. Replace <code>PRIVATE_HOME</code> throughout with the absolute path of the new directory.</p>
        {command(CORE+'check --home "PRIVATE_HOME" --search')}
        <p>Search for <code>margin test</code>. Expect a user message on January 6, 2025 from <code>codex:layout</code>. Press Enter on a blank line to finish. This works without opening Codex. For real archives, select only completed sessions you own. {nav("import","Check supported formats")}.</p>
        <h2>2. Preview the connection</h2>
        <p>Run these commands in the software folder. Use the absolute path of the snapshot’s private setup directory for <code>PRIVATE_HOME</code>. A compatible client starts the local server over standard input and output (stdio). A client requiring a public URL cannot connect directly.</p>
        {command(CORE+'catalog')}
        <p>Expect {TOOLS} definitions, including <code>get_task_context</code>, <code>read_conversation</code> and <code>get_source_message</code>.</p>
        {command(CORE+'connect --home "PRIVATE_HOME" --client codex --dry-run')}
        <p>Inspect the proposed project, command, counts and disconnect instructions privately. For Claude Code use <code>--client claude-code</code> in each client command. Confirm the installed client supports the configuration.</p>
        <h2>3. Approve and check the scope</h2>
        <p>Continue only if you trust this client with {nav("privacy","everything in that snapshot")}. It can forward messages to its provider. To grant access, run the preview command again with <code>--approve-full</code> in place of <code>--dry-run</code>. This creates a dedicated project. Check the connection locally.</p>
        {command(CORE+'test-connection --home "PRIVATE_HOME" --client codex')}
        <p>The probe verifies the tool list and archive totals without starting a model. For a client check, review the generated configuration and open only the printed project in a fresh session. Check any trust prompts. Try this question with the sample.</p>
        {command('Use the new memory server. Check the archive totals, then find the original margin test request. Who made it, on what date, and did the test pass? Cite the source.')}
        <p>With the sample, expect one conversation and one message. The user requested a test on January 6. Its outcome is unknown. If you skipped step 1, substitute a question and expected counts from your own verified snapshot. Compare the original excerpt with your local search. If results come from another archive, disconnect and check other enabled servers.</p>
        <p>In a separate test on Windows, Codex CLI 0.179.0 listed 23 tools and completed six synthetic calls through its app-server. No model turn was run. Claude Code was checked at the configuration and protocol level only.</p>
        <h2>4. Verify revocation</h2>
        {command(CORE+'disconnect --home "PRIVATE_HOME" --client codex')}
        <p>After revocation, repeat the previously successful probe.</p>
        {command(CORE+'test-connection --home "PRIVATE_HOME" --client codex')}
        <p>Expect the probe to fail because the grant is gone. A missing-file error can be normal here. Restart the client and confirm the old connection can no longer retrieve the message. If it still works, stop and inspect other configurations. Old transcripts and provider logs may retain earlier excerpts.</p>
        <h2>What if my laptop is off?</h2>
        <p>The local service needs a running machine. Remote access is outside this release. It would require separate hosting, authentication, client compatibility checks, a budget and a way to revoke access. Never expose the local server directly.</p>""",

        "decisions": f"""<p>Can Harbor go to print? Use amber covers and wait for a signed proof. A later approval concerns a different project. The date alone would point you to the wrong answer.</p>
        <h2>Read the change in context</h2>
        <p>In {nav("demo","the fictional Harbor replay")}, the four messages below serve different purposes. All dates are in January 2025, UTC.</p>
        <p><strong>January 1 · Owner · <code>harbor/h1</code></strong><br>The owner chooses blue covers and requires a signed proof. The first instruction concerns the design. The second governs when printing can begin.</p>
        <p><strong>January 2 · Assistant · <code>harbor/h2</code></strong><br>The assistant recommends printing because a rehearsal passed. A rehearsal gives no evidence that anyone signed the proof.</p>
        <p><strong>January 3 · Owner · <code>harbor/h3</code></strong></p>
        <blockquote>“{quote}”</blockquote>
        <p>The owner reports a failed real print, replaces blue with amber and explicitly keeps the approval condition. A history search for blue can still find the original plan. For the current decision, use the correction.</p>
        <p><strong>January 5 · Owner · <code>orchard/o1</code></strong><br>The owner approves green labels for Orchard. This tells us nothing about Harbor’s proof or print quantity. Both remain unconfirmed.</p>
        <h2>Reproduce the check</h2>
        <p>Open the {link("@/trace.json","recorded tool calls and dated excerpts")} or run the same fictional queries from the {nav("quickstart","extracted software folder")}.</p>
        {command(REPLAY)}
        <p>Compare <code>original</code>, which returns only <code>harbor/h1</code> as of January 1, with <code>thread</code>, which includes the advice and the correction. Use <code>neighbors</code> to check the separate approval. These are retrieved sources. The interpretation above is written for this example.</p>
        <h2>Apply the method to a new question</h2>
        <p>Use {nav("import","local phrase search")} if you remember the owner’s wording. To see proposals and revisions together, ask a {nav("mcp","connected assistant")} to read the surrounding replies and cite the original messages. If the archive lacks the approval, verify it with the owner before acting.</p>
        <p>For a new case, keep the same date cutoff on every historical lookup. Check related project names separately, expand clipped passages and mark any missing outcome unknown.</p>""",

        "evaluation": f"""<p>Run the supplied checks on fictional messages. They test whether retrieval recovered particular sources or withheld information.</p>
        <div class="score">{stamp("Harbor &nbsp; / &nbsp; build-time check")}<h2>{cases}.</h2></div>
        <p>The cases cover a correction, date cutoff, nearby replies, two projects, excluded content, an ambiguous question and linked evidence. The score comes from <code>evaluate.test_cases</code> with <code>examples/checks.json</code>.</p>
        <h2>Repeat the run</h2>
        <p>Use Python 3.11+ with SQLite FTS5 from the source folder. The replay builds temporary indexes and runs the checks against one of them.</p>
        {command(REPLAY)}<p>Compare the <code>harbor</code> counts and the selected source fields to the {link('@/trace.json','recorded results')}. The extra bindery case exercises an outdated condition, ambiguity and a denied lookup separately from the score.</p>
        <h2>What this misses</h2>
        <p>No model writes an answer during this run. A reader could still cite the assistant’s rehearsal as proof of a real success. These tiny public fixtures cannot estimate accuracy on new accounts or unseen questions.</p>
        <h2>What happened on harder questions?</h2>
        <p>On a separate frozen set of 24 fictional questions, an interim build delivered complete evidence for 23, compared with 22 for the earlier portable pilot. A blinded model grader accepted 22 answers for the new build and 21 for the pilot. Both missed an earlier prediction in one answer and failed to name the options in an ambiguous request. One extra pass on a small test is weak evidence. Subsequent fixes make this a development result. See docs/RESULTS.md in the source distribution for methods and limits.</p>
        <p>Three fresh assistant sessions used an earlier ZIP. After changes to the importer and snapshot protections, three scripted installation workflows passed 20 command checks each on the published ZIP. These tests used fictional inputs. {source("docs/RESULTS.md","Read the methods and corrections")}</p>
        <h2>Test your own archive</h2>
        <p>Before tuning, write down expected sources, dates, roles, exclusions and unknowns privately. Save the first run, count missing evidence separately from incorrect answers and hold back new questions for the next build. Retest after any change to approvals.</p>""",

        "research": f"""<p>The {link("https://doi.org/10.5281/zenodo.25495763","December 2026 preprint on Zenodo")} studies an earlier private system, version 0.14.1, for one owner. Its results cannot establish performance for this software or another person.</p>
        <h2>What did the earlier system miss?</h2><p>On 36 reconstructed decision questions, the task brief found the expected conversation in 33 cases but supplied every designated message in only 15. Answers based on that brief passed the model grading criteria in 24 cases, compared with 29 for standalone hybrid search. A tuned replay reused the same questions, so it was not an independent test.</p>
        <h2>Why check individual messages?</h2>
        <p>In retrieval-augmented generation (RAG), a model receives evidence retrieved for the question. Finding the right conversation can still leave out the exact turn that changes the answer. Harbor illustrates a way to check this.</p>
        <p>From the project folder with Python 3.11+ and SQLite FTS5, compare the replayed search and context calls.</p>
        {command(REPLAY)}
        <p>Expect <code>harbor/h1</code> and <code>harbor/h3</code> in <code>terms</code>. Check which one applies at the requested date. Score retrieval and the final answer separately.</p>
        <h2>Replication limits</h2>
        <p>The {nav("evaluation","fictional release checks")} use public examples. They cannot reproduce the private archive, establish generalization or demonstrate that an assistant improved someone’s real outcomes. For an independent trial, use consented local data, freeze questions first and report missing evidence and failures.</p>""",

        "troubleshooting": f"""<p>Keep the originals intact. Work from a clean project folder with the intended Python interpreter and a separate private destination.</p>
        <h2>The first command failed</h2>
        {command(CORE+'doctor')}
        <p>Check Python 3.11+, SQLite 3.35+, JSON and <code>"fts5": true</code>. If the shell opens an app store, use the full interpreter path. In PowerShell, prefix a quoted executable path with <code>&amp;</code>.</p>
        <h2>Conversations are missing</h2>
        <p>Check {nav('import','supported input formats')}, active branches, timestamps and private review decisions. Compare counts before combining sources. Recheck authorship if a previously approved record changed. Keep ambiguous duplicates out until resolved.</p>
        <h2>Results are stale or the client is silent</h2>
        <p>A stdio server waits for its client. Use the {nav('mcp','connection probe')} and check the owner, absolute paths and approved snapshot. After refreshing, reconnect and restart the client, then verify a known citation and an exclusion.</p>
        <h2>A build was interrupted</h2>
        <p>Use a new output directory. For a manual snapshot, replace all capitalized paths and the owner ID below. Choose a verified copy you still have permission to use.</p>
        {command(CORE+'restore --release "OLD_RELEASE" --owner "OWNER_ID" --out "NEW_DIRECTORY"')}
        <p>Verify the restore and repeat your checks before switching clients. A local copy alone cannot recover from loss of the device. Keep raw paths, logs and private messages out of public support requests.</p>""",
    }

def article(route, body):
    index = GUIDES.index(route)
    here = "Field guide"
    following = GUIDES[(index + 1) % len(GUIDES)]
    menu = ''.join(nav(key, PAGES[key][0], "selected" if key == route else "") for key in GUIDES)
    return f"""<div class="wrap reading">
    <aside>{nav('guide', '← &nbsp; Field guide')}{menu}</aside>
    <article>{stamp(here+f' &nbsp; / &nbsp; v{VERSION}')}<h1>{PAGES[route][0]}</h1>
    {body}
    <div class="refs">{link('@/trace.json','Replay data')}{link('@/capabilities.json','Capabilities')}
    {source('tools/build_site.py','Site source')}</div>
    <hr>{nav(following, 'Next &nbsp; / &nbsp; '+PAGES[following][0]+' &nbsp; →')}</article></div>"""


def page(route, content, base):
    name, summary = PAGES[route]
    title = f"{name} · {NAME}"
    canonical = ""
    offline = "../" if route and route != "404" else ""
    if route == "404":
        canonical = '<meta name="robots" content="noindex">'
        offline = base
    elif base:
        url = base + (route + "/" if route else "")
        canonical = f'<link rel="canonical" href="{url}"><meta property="og:url" content="{url}">'
    search = '<script src="@/guide/search.js" defer></script>' if route == "guide" else ""
    menu = ''.join(nav(key, label, "selected" if route == key else "")
                   for key, label in (("demo","Demo"),("guide","Docs"),("privacy","Privacy"),("research","Research")))
    github = link(REPO, "GitHub") if REPO else ""
    result = f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>{title}</title>
<meta name="description" content="{summary}">{canonical}
<meta property="og:type" content="website"><meta property="og:site_name" content="{NAME}">
<meta property="og:title" content="{title}"><meta name="twitter:card" content="summary_large_image">
<meta property="og:image:width" content="1280"><meta property="og:image:height" content="640">
<meta property="og:description" content="{summary}"><meta property="og:image" content="{base or offline}assets/social.png">
<meta property="og:image:alt" content="Personal Memory Builder. One memory for your AI chats.">
<meta name="theme-color" content="#ffffff">
<link rel="icon" href="@/assets/mark.svg"><link rel="stylesheet" href="@/assets/font.css"><link rel="stylesheet" href="@/assets/site.css">
{search}<script src="@/assets/site.js" defer></script>
</head><body>
<a class="skip" href="#main">Skip to content</a>
<header class="top wrap">
<a href="@/index.html" class="wordmark"><img src="@/assets/mark.svg" width="40" height="40" alt="">{NAME}</a>
<button id="toggle" aria-expanded="false" aria-controls="links" hidden>Menu</button>
<nav id="links" aria-label="Primary">{menu}{github}{nav('quickstart','Get started','button')}</nav>
</header>
<main id="main">{content}</main>
<footer class="wrap">
<div><a href="@/index.html" class="wordmark"><img src="@/assets/mark.svg" width="31" height="31" alt="">{NAME}</a>
<p>Version {VERSION} &nbsp; · &nbsp; Apache-2.0 &nbsp; · &nbsp; {link("@/assets/OFL.txt","Font license")}</p></div>
<nav aria-label="More">{nav('research','Research')}{nav('troubleshooting','Help')}{link('@/capabilities.json','Capabilities')}{github}</nav></footer>
</body></html>
"""
    result = result.replace("@/", offline)
    if base:
        # Directory URLs are canonical on the web. Offline readers need explicit filenames.
        result = re.sub(r'href="([^"]*/)index.html(?=["#])', r'href="\1', result)
        result = result.replace('href="index.html"', 'href="./"')
    return result


def encoded(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()


class SearchText(HTMLParser):
    """Index the same public paragraphs available in the static guide."""

    def __init__(self, text):
        super().__init__()
        self.words = []
        self.feed(text)
        self.close()

    def handle_data(self, data):
        self.words.extend(data.lower().split())


def outputs(base="", repo="", ref="v"+VERSION):
    global TRACE, REPO, REF, TOOLS
    CHECK(not base or re.fullmatch(r"https://[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+(?::[0-9]{1,5})?/(?:[\w-]+/)*", base),
          "Use an HTTPS origin with an optional project path")
    CHECK(not repo or re.fullmatch(r"https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repo)
          and repo.split("/")[-1] not in {".", ".."}, "Expected a GitHub repository")
    CHECK(re.fullmatch(r"[0-9a-zA-Z_-][0-9a-zA-Z_.-]*", ref), "Invalid repository ref")
    REPO, REF = repo, ref
    catalog = builder.read_json(ROOT / "capabilities.json")
    TOOLS = len(builder.mcp.TOOLS)
    CHECK((catalog["version"], catalog["license"], catalog["transport"], catalog["tools"]) ==
          (VERSION, "Apache-2.0", "stdio", TOOLS) and sorted(catalog["sources"]) == ["chatgpt", "claude", "codex"],
          "Review site claims against the capability catalog")
    status = {row["id"]: row["status"] for row in catalog["features"]}
    CHECK(status.get("host") == "excluded" and status.get("hybrid") == "experimental",
          "Review deployment and search guidance against the capability catalog")
    TRACE = replay()
    docs = field_notes()
    html = {"": home(), "demo": demo(), "guide": f"""<div class="wrap chapters">
            {stamp(f'Local documentation &nbsp; / &nbsp; v{VERSION}')}<h1>Field guide</h1>
            {chapter_list(True)}</div>""",
            "404": f"""<div class="wrap chapters">{stamp("404")}<h1>Page unavailable</h1>
            <div class="buttons">{nav('guide','Browse the guide','button')}{nav('demo','Try the demo')}</div></div>"""}
    html.update({key: article(key, body) for key, body in docs.items()})
    files = {"trace.json": encoded(TRACE), "capabilities.json": encoded(catalog)}
    search = {k: " ".join(SearchText(v).words) for k, v in docs.items()}
    files["guide/search.js"] = b"window.guideText = " + encoded(search).rstrip() + b";\n"
    for key, body in html.items():
        path = "404.html" if key == "404" else f"{key}/index.html" if key else "index.html"
        files[path] = page(key, body, base).encode()
    if base:
        urls = "".join(f"<url><loc>{base}{key+'/' if key else ''}</loc></url>\n"
                       for key in PAGES if key != "404")
        files["sitemap.xml"] = ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'+urls+'</urlset>\n').encode()
    for asset in ASSETS:
        path = "assets/" + asset
        files[path] = builder.checked_path(SITE / path).read_bytes()
    return files


def generate(out, check=False, **settings):
    out = builder.checked_path(out.absolute())
    if out == SITE:
        CHECK(not any(settings.get(k) for k in ("base", "repo")), "Use a separate --out for a hosted variant")
    elif not check:
        CHECK(not out.exists() and not out.is_relative_to(ROOT), "Use a new destination outside the source tree")
    files = outputs(**settings)
    for name, data in files.items():
        path = out / name
        CHECK(builder.checked_path(path) == path, "Refusing a linked destination")
        if check:
            CHECK(path.is_file() and path.read_bytes() == data, f"Regenerate {name}")
        elif out != SITE or not name.startswith("assets/"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    actual = {file.relative_to(out).as_posix() for file in out.rglob("*") if file.is_file()}
    CHECK(actual == set(files), "Unexpected site files. Review before publishing.")
    return len(files)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="", help="Verified HTTPS site root or project URL")
    parser.add_argument("--repo-url", default="", help="Verified GitHub repository address")
    parser.add_argument("--ref", default="v"+VERSION)
    parser.add_argument("--out", default=SITE, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Replay fixtures and reject stale output")
    mode.add_argument("--trace", action="store_true", help="Print only fictional evidence and test totals")
    args = parser.parse_args()
    if args.trace:
        print(json.dumps(replay(), ensure_ascii=True, indent=2))
        return
    base = args.base_url.rstrip("/") + "/" if args.base_url else ""
    n = generate(args.out, args.check, base=base, repo=args.repo_url.rstrip("/"), ref=args.ref)
    print(f"{'Verified' if args.check else 'Built'} {n} static files for {NAME} {VERSION}")


if __name__ == "__main__":
    main()
