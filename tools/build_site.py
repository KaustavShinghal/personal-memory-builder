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
    "": ("Local AI memory from conversation exports",
         "Turn exported ChatGPT, Claude and Codex conversations into private, searchable AI memory with citations."),
    "demo": ("Can I send Harbor to print?",
             "Replay a fictional decision and inspect the evidence behind each answer."),
    "quickstart": ("Build your first memory", "Run the fictional example, then review your own exports offline."),
    "import": ("Which exports can I use?", "Combine supported ChatGPT, Claude and Codex text in one local index."),
    "privacy": ("What leaves my computer?", "Check where text goes, what a client can read and which steps can cost money."),
    "mcp": ("Connect an assistant", "Give a compatible Model Context Protocol (MCP) client read-only access."),
    "decisions": ("Read a changing decision", "Follow a correction without losing the conditions that still apply."),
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
    <p>Turn your ChatGPT, Claude and Codex exports into one searchable archive on your computer. Trace answers back to the original messages.</p>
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
    <p>Follow a fictional print order across three messages. See which advice the owner corrected and which condition still holds.</p></div>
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
    <p>Open the browser demo or run this command from the extracted source folder.</p>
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
    {stamp("Fictional archive &nbsp; / &nbsp; Replay")}
    <h1>{PAGES["demo"][0]}</h1>
    <p>Select a claim to see its source. These written examples interpret recorded tool results.</p>
    <div class="switcher" hidden><div role="group" aria-label="Choose a case">{toggles}</div>
    <button type="button" id="reset">↺ Reset</button></div>
    <div role="status" class="sr" id="announce"></div>
    {''.join(item[1] for item in scenes.values())}
    <div class="buttons">{nav('quickstart','Try on my computer','button')}
    {nav('evaluation','Reproduce the checks')}{source('examples/conversations.json','Inspect this example on GitHub')}</div></div>"""


def source(path, label):
    return link(f"{REPO}/blob/{REF}/{path}", label) if REPO else ""


def field_notes():
    score = TRACE["harbor"]
    quote = escape(TRACE["calls"]["thread"]["evidence"]["harbor/h3"]["text"])
    cases = f'{score["passed"]} of {score["total"]} cases passed across {score["assertions"]} assertions'
    return {
        "quickstart": f"""<p>{link(REPO+"/releases/tag/"+REF, "Download the source release") if REPO else "Use the source folder that contains this site."} Start with the fictional Harbor archive. The local core needs no API key, model download or paid service.</p>
        <h2>1. Check the interpreter</h2>
        <p>Extract the source package and open a terminal in the folder containing <code>builder.py</code>. Use Python 3.11 or later with SQLite 3.35+, JSON and FTS5. Replace <code>python</code> with your interpreter command if necessary.</p>
        {command(CORE+'doctor')}
        <p>Check for <code>"fts5": true</code> and {TOOLS} tools. If this fails, {nav("troubleshooting","check the interpreter")} first.</p>
        <h2>2. Recover a correction</h2>{command(CORE+'demo')}
        <p>Look for Harbor and a reference to <code>h3</code>. Open the {nav('demo','fictional replay')} and compare the earlier instruction. Here is the original correction.</p>
        <blockquote>“{quote}”</blockquote>
        <h2>3. Review your own files</h2>
        <p>Choose {nav("import","supported exports")} you have permission to process. Use a new, private location outside the project and outside synced folders. Check the {nav("privacy","privacy guide")} before starting.</p>
        {command(CORE+'setup')}
        <p>Follow the local prompts. The first inventory starts with no approvals. Use <code>v 1</code> to inspect the first row. If it belongs to this owner and the whole chat can be included, use <code>a 1</code>. Hold uncertain chats. Press <code>b</code> to check totals, then type <code>build</code> only when ready.</p>
        <h2>4. Verify a source</h2><p>Replace <code>PRIVATE_HOME</code> with the absolute path you chose.</p>
        {command(CORE+'check --home "PRIVATE_HOME" --search')}
        <p>Type an exact phrase from an owner message. Check the speaker, date and wording. Verify a withheld example stays out before {nav('mcp','connecting a client')}.</p>
        <h2>Working with an assistant?</h2>
        <p>Use this prompt only in a tool you trust to run local commands. An assistant with file access may see more than its memory connection exposes.</p>
        {command('Read START_HERE.md. Run doctor and the fictional demo. Show the dated Harbor correction and explain what still needs approval. Stop before opening my files or connecting a client.')}""",

        "import": f"""<p>Choose your local export files during {nav("quickstart","guided setup")}. Use one owner per index. Keep the originals unchanged and review skipped records before you rely on the result.</p>
        <h2>ChatGPT</h2>
        <p>Select a conversation JSON list or a ZIP containing <code>conversations.json</code> or numbered <code>conversations-*.json</code> shards. The reader follows the active branch back from <code>current_node</code>. Missing paths, hidden turns and alternate replies can account for gaps.</p>
        <h2>Claude</h2>
        <p>Use account-export conversation JSON with <code>chat_messages</code> or a ZIP containing <code>conversations.json</code>. Flat lists retain export order. For a tree without an explicit current leaf, a unique latest leaf is a heuristic. Verify it against the conversation. Local session JSONL is a different format.</p>
        <h2>Codex</h2>
        <p>Choose rollout JSONL or a ZIP of rollouts with session metadata. Put segments for one session in the same ZIP. Missing headers, ambiguous splits, delegated sessions and replay-only forks can leave holes. Check a visible original before treating coverage as complete.</p>
        <h2>Combining exports</h2>
        <p>Start with a known dated message from each product. Check its original speaker and UTC date. Matching content across tools may be separate records. Repeated IDs within one file can be excluded. Across files, identical copies of the same platform ID count once. Resolve conflicting revisions before rebuilding.</p>
        <p>This is a text archive. Attachments, arbitrary email and native Gemini exports are outside these three readers. Review the private inventory for excluded or undated messages and shared-account content.</p>
        {command(CORE+'setup')}
        <p>With Python 3.11+ in the source folder, expect a guided selection and review before indexing. Compare the counts to each original file.</p>""",

        "privacy": f"""<p>Offline indexing and local command-line queries stay on your computer. An approved client can retrieve every included message and derived summary through repeated queries. It may forward text to a provider. Check its settings and account before granting access.</p>
        <figure><a href="@/assets/architecture.svg"><img src="@/assets/architecture.svg" width="900" height="420" alt="Selected text goes through review into local SQLite. A connected MCP client could forward eligible text to its model provider."></a></figure>
        <h2>Keep a private copy</h2>
        <p>The SQLite files, reports and backups can contain readable personal text. Use a restricted, non-synced folder and device encryption. Review permissions separately for backups. Local processing by itself cannot protect against someone who can open your files.</p>
        <h2>Shared export?</h2>
        <p>Hold uncertain conversations. Confirm authorship one conversation at a time and exclude anything outside scope. Automatic screening can miss private content. Disconnect readers before withdrawing a source. Rebuild, verify a denied lookup and check any earlier copies or provider histories separately.</p>
        <h2>What costs money?</h2>
        <p>No paid API is required for the local core. You supply the hardware and storage. Model subscriptions, optional external processing, hosting and backups can have separate costs. Staging excerpts for upload creates another sensitive copy. Obtain approval for the provider, content, retention and budget first.</p>
        <h2>Try a withheld lookup</h2><p>Run this in the source folder with Python 3.11+ and SQLite FTS5. It uses only the fictional fixtures.</p>
        {command(REPLAY)}<p>Look for <code>held</code> with <code>"result": null</code>. This checks a synthetic exclusion. Your own review still matters.</p>""",

        "mcp": f"""<p>A compatible local client can start the read-only server over standard input and output (stdio). A client that requires a public URL cannot connect directly. Import support for a platform does not establish client compatibility.</p>
        <h2>Check before connecting</h2>
        <p>Start in the source folder with a {nav("quickstart","verified guided build")}. Check the local tool catalog.</p>
        {command(CORE+'catalog')}
        <p>Expect {TOOLS} definitions, including <code>get_task_context</code>, <code>read_conversation</code> and <code>get_source_message</code>.</p>
        <h2>Preview the client configuration</h2>
        <p>Replace <code>PRIVATE_HOME</code> with the absolute directory from setup. The guided configuration targets are <code>codex</code> and <code>claude-code</code>. Confirm the installed client supports this configuration before use.</p>
        {command(CORE+'connect --home "PRIVATE_HOME" --client codex --dry-run')}
        <p>Read the preview. Only after approving full eligible archive access, replace <code>--dry-run</code> with <code>--approve-full</code>. Open the generated project in a trusted client. Review any prompt before enabling a server.</p>
        {command(CORE+'test-connection --home "PRIVATE_HOME" --client codex')}
        <p>The local probe checks the protocol. In a separate test, Codex CLI 0.179.0 on Windows listed 23 tools and completed six synthetic calls through its app-server. No model turn was run. Claude Code was checked at the configuration and protocol level only. Independently start a fresh client session. Ask for one known message with its date and speaker, then a withheld one. Stop on unexpected evidence.</p>
        <h2>Disconnect</h2>
        {command(CORE+'disconnect --home "PRIVATE_HOME" --client codex')}
        <p>Close the client and confirm the connection no longer works. Previously exposed excerpts can persist in client history.</p>
        <h2>What if my laptop is off?</h2>
        <p>The local service needs a running machine. Remote access is outside this release. It would require separate hosting, authentication, client compatibility checks, a budget and a way to revoke access. Never expose the local server directly.</p>""",

        "decisions": f"""<p>Find the original instruction and follow its replies. Check who changed what, when the change applied and which conditions survived.</p>
        <h2>1. Compare like with like</h2>
        <p>In {nav("demo","the Harbor replay")}, the January 1 owner message sets a blue cover and a signed-proof requirement. On January 3 the same owner switches to amber and repeats the requirement. January 5 approval concerns Orchard alone.</p>
        <h2>2. Separate advice from outcomes</h2>
        <p>The assistant recommends printing after a rehearsal. The owner later reports a real print failure. Wait for a signed proof. The archive does not establish quantity, or tell us whether anything changed after its last entry.</p>
        <h2>3. Inspect the evidence</h2>
        <p>From the project folder with Python 3.11+ and SQLite FTS5, replay the fictional retrieval calls.</p>
        {command(REPLAY)}
        <p>The <code>terms</code> lookup matches owner messages containing Harbor. This example uses offline text search. Optional local vector ranking is experimental and requires separate model files. <code>original</code> restricts the task context to January 1 and returns only <code>harbor/h1</code>. <code>thread</code> includes the assistant’s reply and the correction. The editorial conclusion on this page comes from reading those sources together.</p>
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
<meta property="og:type" content="website"><meta property="og:title" content="{title}">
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
