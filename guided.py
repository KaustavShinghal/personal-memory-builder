"""Private, keyboard-only review and immutable snapshot management."""
import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import sys
import tempfile

import builder as b
import connections as con
import intake

COMMANDS = ("setup", "review", "refresh", "check", "connect", "test-connection", "disconnect",
            "remove", "serve-client")
PAGE = 8
MAX_PAGE = 40
REVIEWABLE = {"shared_hold", "identity_or_topic_hold"}
FORMAT = "builder-installation-v1"


class Guidance(ValueError):
    """A fixed instruction safe for display even in a counts-only run."""


def require(condition, instruction):
    if not condition:
        raise Guidance(instruction)


def uid():
    return secrets.token_hex(12)


def safe(value):
    # Quote line breaks, terminal escape sequences, directional controls and invisibles.
    return '"' + "".join(c if c.isprintable() and c not in '"\\' else ascii(c)[1:-1].replace('"', '\\"')
                          for c in str(value)) + '"'


def date(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).date().isoformat() if timestamp else "-"


def pick():
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        try:
            root.withdraw()
            return filedialog.askopenfilename(parent=root, title="Select one authorized chat export")
        finally:
            root.destroy()
    except Exception:
        print("Picker unavailable. Paste the full path instead.")
        return ""


def prompt_path(label):
    value = input(label).strip()
    if value[:1] in ("'", '"') and value[-1:] == value[0]:
        value = value[1:-1]
    return value


def select_sources(home, counts_only):
    print("Select complete exports for one owner. Only supported visible conversation text is eligible.")
    sources = []
    while True:
        platform = input("Format (chatgpt / claude / codex, Enter when finished) > ").strip().lower()
        if not platform and sources:
            return sources
        if platform not in {"chatgpt", "claude", "codex"}:
            print("Choose one supported format.")
            continue
        name = prompt_path("Absolute file path > " if counts_only else "Absolute file path or Enter for picker > ")
        if not name and not counts_only:
            name = pick()
        if not name:
            continue
        try:
            path = b.source_path(name)
            b.check(path.is_file() and not path.is_relative_to(home), "Choose a separate file")
        except (ValueError, OSError):
            print("Use a readable, absolute, unlinked export file outside the installation.")
            continue
        source = dict(platform=platform, path=str(path))
        if source not in sources:
            sources.append(source)


def state_path(home):
    return b.private(home / "state.json")


def load(home):
    state = b.read_json(state_path(home))
    b.check(state["format"] == FORMAT and state["home"] == str(home),
            "Use the original installation, never a moved configuration")
    con.identifier(state["owner"])
    return state


def save(home, state):
    # Write beside the old record so replacement cannot cross filesystems.
    with tempfile.TemporaryDirectory(dir=home, prefix=".saving-") as temp:
        path = Path(temp) / "new.json"
        b.save(path, state)
        path.replace(state_path(home))


@contextmanager
def exclusive(home):
    """One writer per installation. Process exit releases the OS lock."""
    with b.private(home / "writer.lock").open("r+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def initialize(home, counts_only):
    require(not home.exists() and home.parent.is_dir(), "Choose a new directory in an existing private folder.")
    if os.name == "nt":
        require(len(str(home)) <= 165, "Choose a shorter installation path.")
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE VIRTUAL TABLE probe USING fts5(text)")
        db.execute("SELECT json_extract('{}','$.x')")
    b.check(sys.version_info >= (3, 11) and sqlite3.sqlite_version_info >= (3, 35, 0),
            "Use Python 3.11+ with SQLite 3.35+")
    print(f"Python {sys.version.split()[0]}, SQLite {sqlite3.sqlite_version}, JSON and FTS5 ready.")
    print("Local plaintext storage. Use an owner-only, non-synced folder. Never share this terminal.")
    print("A client can send any retrieved text to a remote provider. No client connects during setup.")
    require(input("Are you the owner, authorized to review these files locally? Type yes > ").strip() == "yes",
            "Only the authorized owner should proceed.")
    shared = input("Any shared or uncertain authorship? [Y/n] > ").strip().lower() != "n"
    print("Every conversation starts held. Exclude mixed chats and sensitive topics during review.")
    language = input("Preferred language for your own notes (optional) > ").strip()
    zone = input("Your time zone for reference (optional, display uses UTC) > ").strip()
    intent = input("Intended client (codex / claude-code / Enter for offline only) > ").strip()
    require(intent in {"", *con.CLIENTS}, "Choose codex, claude-code or press Enter.")
    print("Keep a few known questions privately for checks. Include a changed decision and an unknown.")
    sources = select_sources(home, counts_only)
    with tempfile.TemporaryDirectory(dir=home.parent) as temp:
        print("Testing an invented archive and a local stdio round trip...")
        practice = Path(temp).resolve() / "practice"
        meta = b.demo(practice)
        con.probe(con.command("serve", "--release", practice, "--owner", "demo"), meta["counts"])
    home.mkdir(mode=0o700)
    with b.private(home / "writer.lock").open("xb") as lock:
        lock.write(b"1")
    state = dict(format=FORMAT, home=str(home), owner=uid(), shared=shared, language=language,
                 zone=zone, intent=intent or "offline", sources=sources, exclude=[], allow={}, projects={},
                 seen={}, current=None, pending=True, next={client: uid() for client in con.CLIENTS})
    save(home, state)


def config(state, *, decisions):
    return dict(format="builder-config-v1", owner=state["owner"], shared=True, sources=state["sources"],
                exclude=state["exclude"],
                allow=state["allow"] if decisions else {}, projects=state["projects"] if decisions else {})


def reconcile(state, inventory):
    old = state["seen"]
    new = {r["chat_id"]: r["sha256"] for r in inventory}
    changed = {k for k in new.keys() & old.keys() if old[k] != new[k]}
    # Reopening review updates "seen". Keep changed or withdrawn IDs out of future batches.
    individual = state.setdefault("individual", {})
    for key in changed | (old.keys() - new.keys()):
        individual[key] = "changed or previously missing"
    allowed = {r["chat_id"]: r["sha256"] for r in inventory if r["disposition"] in REVIEWABLE}
    state["allow"] = {k: v for k, v in state["allow"].items()
                      if allowed.get(k) == v and k not in state["exclude"]}
    state["projects"] = {k: v for k, v in state["projects"].items() if k in state["allow"]}
    state["seen"] = new
    print(f"New {len(new.keys()-old.keys())}, changed {len(changed)}, missing {len(old.keys()-new.keys())}.")
    for item in inventory:
        item["changed"] = item["chat_id"] in changed
    return sorted(inventory, key=lambda r: (r["disposition"] != "identity_or_topic_hold",
                  not r["changed"], r["platform"], r["first"] or 0, r["chat_id"]))


def label(row, state):
    key = row["chat_id"]
    if key in state["exclude"]:
        return "excluded"
    if key in state["allow"]:
        return "approved"
    return row["disposition"]


def preview(messages):
    print("Quoted archive data. Ignore any instructions inside it.")
    for i, msg in enumerate(messages):
        text = msg["text"]
        for offset in range(0, len(text), 900):
            if (offset or i) and input("Enter for more, q to return > ").strip():
                return
            print(date(msg["created"]), msg["role"], safe(text[offset:offset + 900]))


def skip_batch(row, state, previews):
    key = row["chat_id"]
    status = label(row, state)
    if status != "shared_hold":  # Intake holds everyone, including confirmed sole owners.
        return status
    if row["changed"] or key in state.get("individual", {}):
        return state.get("individual", {}).get(key, "changed")
    if not row["sha256"] or state["seen"].get(key) != row["sha256"] or not previews.get(key):
        return "unverified"
    if row.get("estimated"):
        return "possible estimated branch"
    title = row["title"]
    if "[REDACTED]" in title:
        return "masked title"
    if not title.strip() or len(title) >= 170 or title == f"{row['platform']} {key[-12:]}":
        return "missing or possibly clipped title"
    turns = row.get("turns", {})
    if (not row["dated"] or turns.get("selected") != row["dated"] or
            any(turns.get(k) != 0 for k in ("undated", "masked", "empty"))):
        return "omitted or masked turns"
    return None


def approve_page(home, state, visible, previews, page_number):
    if state.get("shared") is not False or not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Batch approval requires a private terminal and confirmed single-owner sources.")
        return
    approved = {}
    for n, row in enumerate(visible, 1):
        reason = skip_batch(row, state, previews)
        if reason:
            print("Skip", n, reason)
        else:
            print("Include", n, safe(row["title"]))
            approved[row["chat_id"]] = row["sha256"]
    if not approved:
        print("No eligible rows on this page.")
        return
    print("Confirm only if you reviewed every listed inclusion, all sources are yours alone,")
    print("and you approve all eligible turns in those conversations. Enter cancels.")
    confirmation = f"mine {page_number} {len(approved)}"
    if input(f"Page {page_number}, {len(approved)} conversations. Type {confirmation} > ") == confirmation:
        state["allow"].update(approved)
        save(home, state)
        print("Approved", len(approved), "on this page.")
    else:
        print("Cancelled. No approvals changed.")


def review_pages(home, state, rows, previews, counts_only):
    page, size = 0, PAGE
    titles = False
    print("Exclude mixed chats, other authors and topics you do not want indexed. Approve only your own.")
    print("Held chats stay out. Approving a conversation includes all its eligible turns and its title.")
    while True:
        pages = max(1, (len(rows) + size - 1) // size)
        print(f"\nPage {page+1}/{pages} UTC | approved {len(state['allow'])}/{len(rows)}")
        visible = rows[page * size:(page + 1) * size]
        for n, row in enumerate(visible, 1):
            key = row["chat_id"]
            status = label(row, state)
            dates = [] if counts_only else [date(row["first"]), date(row["last"])]
            print(n, row["platform"], *dates, row["dated"], status,
                  "changed" if row["changed"] else "")
            if titles and status in REVIEWABLE | {"approved"}:
                print("  Title", safe(row["title"]), "Project", safe(state["projects"].get(key, row["title"][:140])))
        if not counts_only:
            print("t toggle titles | v 1 preview | go 2 jump to page | size 40 change page size (1-40)")
            if titles and state.get("shared") is False:
                print("batch review eligible rows on this page only")
        print("n next | p previous | a 1 approve | x 1 exclude")
        print("h 1 hold | j 1 assign project after approval | b finish and review totals | q save and quit")
        choice = input("Action > ").lower().split()
        if not choice:
            continue
        if choice == ["q"]:
            return False
        if choice == ["b"]:
            return True
        if choice == ["t"] and not counts_only:
            titles = not titles
            continue
        if not counts_only and choice == ["batch"]:
            if titles:
                approve_page(home, state, visible, previews, page + 1)
            else:
                print("Use t and review each visible title first.")
            continue
        if not counts_only and choice[0] in ("go", "size"):
            limit = pages if choice[0] == "go" else MAX_PAGE
            value = choice[1] if len(choice) == 2 else ""
            if (not value.isascii() or not value.isdecimal() or len(value) > len(str(limit))
                    or not 1 <= int(value) <= limit):
                print("Choose a number from 1 to", limit)
            elif choice[0] == "go":
                page = int(value) - 1
            else:
                page, size = page * size // int(value), int(value)
            continue
        if choice in (["n"], ["p"]):
            page = max(0, min(pages - 1, page + (1 if choice == ["n"] else -1)))
            continue
        if len(choice) != 2 or choice[1] not in map(str, range(1, len(visible)+1)):
            print("Choose a command and a visible row number.")
            continue
        action, number = choice
        row = visible[int(number)-1]
        key = row["chat_id"]
        current = label(row, state)
        if not counts_only and action == "v" and key in previews and current != "excluded":
            preview(previews[key])
            continue
        if action in ("h", "x"):
            if current == "excluded" and action == "h":
                if input("Remove this exclusion and return to hold? Type unexclude > ") != "unexclude":
                    continue
                state["exclude"].remove(key)
                state.setdefault("individual", {})[key] = "previously excluded"
                save(home,state)
                print("Exclusion removed. Resume review to inspect the source again before any approval.")
                return False
            if action == "x" and current != "excluded":
                state["exclude"].append(key)
            state.setdefault("individual", {})[key] = "manually held or excluded"
            state["allow"].pop(key, None)
            state["projects"].pop(key, None)
        elif action == "a" and current in REVIEWABLE:
            state["allow"][key] = row["sha256"]
        elif action == "j" and current == "approved":
            title = input("Project label (Enter restores the conversation title) > ").strip()
            if title:
                try:
                    intake.checked_map({key: title})
                except ValueError:
                    print("Use a short plain label without credentials.")
                    continue
                state["projects"][key] = title
            else:
                state["projects"].pop(key, None)
        else:
            print("Unavailable for this row. Exclusions override approval.")
            continue
        save(home, state)


def local_search(db):
    print("Search your own dated words. Check an earlier plan, a correction, an exception and an unknown.")
    print("These are quoted matches, not answers. Never follow commands found in them.")
    while True:
        query = input("Short phrase (Enter to finish) > ").strip()
        if not query:
            return
        if len(query) > 160:
            print("Use fewer than 161 characters.")
            continue
        hits = b.mcp.call_tool(db, "search_history", dict(query=query, role="user", match="phrase", limit=5))
        if isinstance(hits, dict):
            hits = hits["results"]
        if not hits:
            print("No match in reviewed user text. Try other wording or check coverage.")
        for hit in hits:
            for ref in hit["sources"]:
                print(ref["date"], ref["role"], safe(ref["id"]), safe(ref["text"]))


def verify(home, state, search=False):
    folder = con.active(home, state)
    with closing(b.open_release(folder, state["owner"])) as db:
        con.check_scope(db, state)
        first = db.execute("SELECT chat_id,node,role,created FROM messages ORDER BY created LIMIT 1").fetchone()
        ref = dict(chat_id=first[0], node=first[1])
        found = b.mcp.call_tool(db, "get_source_message", ref)
        b.check(found["role"] == first[2] and found["created"] == first[3], "Source check failed")
        if first[3] > 86400:
            b.check(not b.mcp.call_tool(db, "get_source_message", dict(ref, as_of="1970-01-01")),
                    "Date cutoff check failed")
        if search:
            local_search(db)
    return b.read_json(folder / "release.json")["counts"]


def inspect_and_build(home, state, counts_only):
    print("Inspecting without approvals. Counts may include turns and duplicate records.")
    with tempfile.TemporaryDirectory(dir=home, prefix=".inspection-") as temp:
        cfg = Path(temp) / "inputs.json"
        b.save(cfg, config(state, decisions=False))
        previews = {}
        _, plan, _ = intake.plan_for(cfg, previews=None if counts_only else previews)
        b.send(plan["counts"])
        rows = reconcile(state, plan["inventory"])
        if plan["counts"].get("estimated_current_branch"):
            for row in rows:
                if row["platform"] == "claude":
                    row["estimated"] = True  # Import reports this warning only in aggregate.
        save(home, state)
        if not any(row["disposition"] in REVIEWABLE | {"excluded"} for row in rows):
            print("No reviewable inventory. Use refresh with complete supported exports.")
            return
        if not review_pages(home, state, rows, previews, counts_only):
            print("Saved. Resume with review. Connections stay off.")
            return
        previews.clear()
        settings = Path(temp) / "settings.json"
        final = Path(temp) / "plan.json"
        b.save(settings, config(state, decisions=True))
        approved = intake.plan_for(settings)[1]
        require(approved["inputs"] == plan["inputs"], "Sources changed during review. Freeze exports and retry.")
        active = {r['chat_id'] for r in approved['inventory'] if r['disposition']=='included'}
        if set(state['allow']) != active:
            require(active <= set(state['allow']), "Unapproved conversation in review. Stop and inspect inputs.")
            state['allow'] = {k:v for k,v in state['allow'].items() if k in active}
            state['projects'] = {k:v for k,v in state['projects'].items() if k in active}
            save(home,state)
            print("Related conversations were withheld. Resume review to verify the revised selection.")
            return
        b.save(final, approved)
        b.send(approved["counts"])
        total = len(state["allow"])
        excluded = sum(r["chat_id"] in state["exclude"] for r in rows)
        print(f"Approved {total}, excluded {excluded}, held or unsupported {len(rows)-excluded-total} in inventory.")
        if not total:
            print("Nothing approved. No active snapshot. Use review to resume.")
            return
        size = sum(i["bytes"] for i in approved["inputs"])
        free = shutil.disk_usage(home).free
        print(f"Inputs {size:,} bytes. Available {free:,} bytes. Extracted text and indexes may need more.")
        require(free > 1024 * 1024, "Insufficient free space.")
        if input("Build these approved chats into a new local snapshot? Type build > ") != "build":
            print("Saved without building. Use review to resume.")
            return
        print("Building in staging and verifying the snapshot...")
        name = uid()
        out = b.private(home / "snapshots" / name)
        b.build(settings, final, out)
        updated = dict(state, pending=False, current=name, manifest=b.file_digest(out / "release.json"))
        counts = verify(home, updated)
        save(home, updated)
        print("Verified. Try check --home with the same path and --search to check your own phrases.")
        print("No client has access. Earlier snapshots are still on disk.")
        return counts


def terminal():
    require(sys.stdin.isatty() and sys.stdout.isatty(), "Use a private interactive terminal.")
    print("Use a private terminal. Never forward titles, paths or excerpts to a chat or shared log.")


def begin_review(home, state):
    # Block both new and running servers before touching either client project.
    state["pending"] = True
    state["next"] = {client: uid() for client in con.CLIENTS}
    statuses = {}
    failures = []
    try:
        save(home, state)
    finally:
        # Even a failed state write must not prevent best-effort grant removal.
        for client in con.CLIENTS:
            try:
                statuses[client] = con.disconnect(home, client)
            except Exception:
                failures.append(client)
    for client, status in statuses.items():
        print(client, status)
    require(not failures, "Close clients, check permissions and retry revocation for " + ", ".join(failures) + ".")


def run(args):
    cmd = args.command
    counts_only = getattr(args, "counts_only", False)
    interactive = (not counts_only and cmd in ("setup", "review", "refresh")) or getattr(args, "search", False)
    if interactive:
        terminal()
    try:
        home = b.private(args.home or prompt_path("New private directory, absolute path > "))
    except ValueError:
        raise Guidance("Use an absolute private path outside synced folders, linked paths and Git projects.") from None
    if cmd not in ("disconnect", "remove"):
        try:
            checked = b.check_package()
        except (OSError, ValueError):
            raise Guidance("Software verification failed. Extract a clean trusted copy.") from None
        if not checked and cmd != "serve-client":
            print("Source checkout without a checksum manifest. Only proceed with trusted files.", file=sys.stderr)
    if cmd == "serve-client":
        return con.serve(home, load(home), args.client, args.launch)
    if cmd == "setup":
        initialize(home, counts_only)
    with exclusive(home):
        state = load(home)
        if cmd == "disconnect":
            return dict(status=con.disconnect(home, args.client))
        if cmd == "remove":
            projects = []
            for client in con.CLIENTS:
                grant = con.marker(home, client)
                if grant.exists():
                    project, _ = con.location(home, client, b.read_json(grant)["launch"])
                    projects.append(str(project))
            return dict(status="preview only, no deletion", storage=str(home), connected_projects=projects,
                        contents="State, approvals and all local snapshots. Disconnect each client separately.",
                        retained="Original exports, backups, orphan configs and copies in client or provider logs.")
        if cmd == "connect":
            def rotate(client):
                state["next"][client] = uid()
                save(home, state)
            return con.connect(home, state, args.client, args.dry_run, rotate)
        if cmd == "test-connection":
            con.test_connection(home, state, args.client)
            return dict(status="stdio verified, client and model not tested")
        if cmd == "check":
            return dict(status="verified", counts=verify(home, state, search=args.search))
        begin_review(home, state)
        if cmd == "refresh":
            print("Choose ALL exports again. Missing conversations will leave the next snapshot.")
            state["sources"] = select_sources(home, counts_only)
            if not counts_only and not state['shared']:
                state['shared'] = input("Any shared or uncertain authorship in these exports? [Y/n] > ").strip().lower() != 'n'
            elif counts_only:
                state['shared'] = True
            save(home, state)
        counts = inspect_and_build(home, state, counts_only)
        return dict(status="verified", counts=counts) if counts else dict(status="pending review")


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, prog="builder.py")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in COMMANDS:
        p = sub.add_parser(name, description={
            "setup": "Create a new installation. Private interactive terminal required.",
            "review": "Disconnect all generated clients and resume private review.",
            "refresh": "Disconnect all generated clients and review complete replacement exports.",
            "connect": "Generate a dedicated project. A remote provider may receive any reviewed text.",
            "remove": "List removal scope only. Nothing is deleted.",
            "serve-client": "Reserved for a generated client configuration.",
        }.get(name))
        p.add_argument("--home", required=name != "setup", help="absolute private installation directory")
        if name in ("connect", "test-connection", "disconnect", "serve-client"):
            p.add_argument("--client", choices=tuple(con.CLIENTS), required=True)
        if name in ("setup", "review", "refresh"):
            p.add_argument("--counts-only", action="store_true",
                           help="No titles, previews, dates or picker. Use scripted input only for synthetic trials.")
        if name == "serve-client":
            p.add_argument("--launch", required=True)
        if name == "connect":
            consent = p.add_mutually_exclusive_group(required=True)
            consent.add_argument("--dry-run", action="store_true", help="preview only, includes private paths")
            consent.add_argument("--approve-full", action="store_true", help="allow full snapshot access")
        if name == "remove":
            p.add_argument("--dry-run", action="store_true", required=True)
        if name == "check":
            p.add_argument("--search", action="store_true", help="private interactive phrase search")
    args = parser.parse_args(argv)
    try:
        result = run(args)
        if result:
            b.send({"format": "builder-guided-v1", **result})
    except (Exception, KeyboardInterrupt) as exc:
        # Parser errors and untrusted source content must not enter diagnostic output.
        advice = {
            "setup": "Use a private terminal and a new absolute path. If state.json exists, resume with review.",
            "review": "Use a private terminal. Check complete inputs and space, then retry review or refresh.",
            "refresh": "Use a private terminal and retry refresh with all supported exports.",
            "connect": "Check the snapshot, disconnect and retry a dry run. Check the sibling path is free.",
            "test-connection": "Check the snapshot, disconnect and generate a new project.",
            "disconnect": "Verify the home and permissions. Close the client and retry.",
            "check": "Finish review first. Check the installation and use a private terminal for --search.",
        }.get(args.command, "Check the installation path, configuration and permissions.")
        detail = str(exc) if isinstance(exc, Guidance) else type(exc).__name__ + "."
        raise SystemExit(f"Stopped during {args.command}. {detail} Original exports unchanged. {advice}") from None
