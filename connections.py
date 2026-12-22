"""One revocable stdio launch per client. Never edit an existing project."""
from contextlib import closing
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib

import builder as b

CLIENTS = {"codex": ".codex/config.toml", "claude-code": ".mcp.json"}


def identifier(value):
    b.check(isinstance(value, str) and re.fullmatch("[a-f0-9]{24}", value), "Invalid installation record")
    return value


def location(home, client, launch):
    project = b.private(home.with_name(f"{home.name}-{client}-{identifier(launch)}"))
    return project, b.private(project / CLIENTS[client])


def marker(home, client):
    return b.private(home / f"{client}.grant")


def disconnect(home, client):
    path = marker(home, client)
    if not path.exists():
        return "already disconnected"
    # Revoke even if config cleanup fails, the interpreter moved, or the index disappeared.
    try:
        record = b.read_json(path)
    except (OSError, ValueError, RecursionError):
        return "revoked, could not verify configuration for cleanup"
    finally:
        path.unlink()
    try:
        project, config = location(home, client, record["launch"])
        if config.exists():
            if not config.is_file() or b.file_digest(config) != record["config"]:
                return "revoked, changed configuration left in place"
            config.unlink()
    except (OSError, ValueError, KeyError, TypeError):
        return "revoked, configuration cleanup skipped. Inspect the client project privately."
    for directory in (config.parent, project):
        try:
            directory.rmdir()  # Only empty, generated directories.
        except OSError:
            pass
    return "revoked"


def command(*args):
    return [str(Path(sys.executable).absolute()), "-I", "-B", "-X", "utf8",
            str(b.HERE / "builder.py"), *map(str, args)]


def render(home, client, launch):
    project, config = location(home, client, launch)
    cmd, *args = command("serve-client", "--home", home, "--client", client, "--launch", launch)
    b.check(all("$" + "{" not in v and v.isprintable() for v in [cmd, *args]),
            "Use paths without variable references or control characters")
    key = "memory_" + launch[:10]
    entry = dict(command=cmd, args=args)
    if client == "codex":
        def quoted(s):
            return json.dumps(s, ensure_ascii=False)
        body = f"[mcp_servers.{key}]\ncommand = {quoted(cmd)}\nargs = {quoted(args)}\n"
        parsed = tomllib.loads(body)["mcp_servers"][key]
    else:
        entry["type"] = "stdio"
        body = json.dumps({"mcpServers": {key: entry}}, ensure_ascii=False, indent=2) + "\n"
        parsed = json.loads(body)["mcpServers"][key]
    b.check(entry == parsed, "Client config round trip failed")
    return project, config, body, [parsed["command"], *parsed["args"]]


def active(home, state):
    b.check(state["pending"] is False and state["current"], "Finish review and build first")
    folder = b.private(home / "snapshots" / identifier(state["current"]))
    b.check(b.file_digest(b.private(folder / "release.json")) == state["manifest"],
            "Active snapshot no longer matches the installation")
    return folder


def check_scope(db, state):
    labels = dict(db.execute("SELECT chat_id,project FROM history_registry"))
    ids = {r[0] for r in db.execute("SELECT id FROM chats")}
    b.check(ids == set(state["allow"]) == set(labels) and not ids.intersection(state["exclude"])
            and all(state["seen"].get(k) == state["allow"][k] for k in ids)
            and all(labels.get(k) == v for k, v in state["projects"].items()),
            "Snapshot no longer matches review")


def authorized(home, client, record):
    try:
        _, path = location(home, client, record["launch"])
        return (b.read_json(marker(home, client)) == record
                and b.file_digest(path) == record["config"])
    except (ValueError, KeyError, OSError, TypeError):
        return False


def registered(home, state, client, launch):
    folder = active(home, state)
    record = b.read_json(marker(home, client))
    b.check(identifier(launch) == record["launch"] and client == record["client"]
            and state["owner"] == record["owner"] and state["manifest"] == record["manifest"]
            and state["current"] == record["snapshot"] and authorized(home, client, record),
            "Connection expired or changed")
    return folder, record


def serve(home, state, client, launch):
    folder, record = registered(home, state, client, launch)
    # Recheck replacements, including a missing installation or a pending review.
    # Rotating another client's launch identifier leaves this client's scope intact.
    expected = {k: v for k, v in state.items() if k != "next"}

    def valid():
        try:
            current = b.read_json(b.private(home / "state.json"))
            current.pop("next", None)
            return (current["pending"] is False and current == expected
                    and authorized(home, client, record))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return False

    with closing(b.open_release(folder, state["owner"])) as db:
        check_scope(db, state)
        b.serve(db, folder, authorized=valid)


def probe(args, counts):
    """Exercise the server subprocess with a minimal environment and no AI client."""
    version = b.mcp.VERSIONS[0]
    requests = [
        dict(id=1, method="initialize", params=dict(protocolVersion=version, capabilities={},
             clientInfo=dict(name="local-check", version="1.0.0"))),
        dict(method="notifications/initialized"),
        dict(id=2, method="tools/list", params={}),
        dict(id=3, method="tools/call", params=dict(name="get_archive_overview", arguments={"limit": 1})),
    ]
    data = "".join(json.dumps(dict(jsonrpc="2.0", **r)) + "\n" for r in requests)
    env = {k: os.environ[k] for k in ("SystemRoot", "TEMP", "TMP", "TMPDIR") if k in os.environ}
    reply = subprocess.run(args, input=data, capture_output=True, encoding="utf-8", timeout=120, env=env)
    frames = [json.loads(line) for line in reply.stdout.splitlines()]
    b.check(reply.returncode == 0 and [r["id"] for r in frames] == [1, 2, 3]
            and all(r["jsonrpc"] == "2.0" and "result" in r for r in frames)
            and frames[0]["result"]["protocolVersion"] == version
            and {t["name"] for t in frames[1]["result"]["tools"]} == set(b.mcp.TOOLS)
            and not frames[2]["result"].get("isError"), "Local protocol probe failed")
    totals = json.loads(frames[2]["result"]["content"][0]["text"])["totals"]
    b.check((totals["conversations"], totals["messages"]) == (counts["chats"], counts["messages"]),
            "Protocol totals do not match")


def test_connection(home, state, client):
    launch = b.read_json(marker(home, client))["launch"]
    folder, record = registered(home, state, client, launch)
    _, _, body, args = render(home, client, launch)
    b.check(b.digest(body) == record["config"], "Interpreter or software changed. Disconnect first")
    probe(args, b.release_checks(folder, state["owner"])["counts"])


def connect(home, state, client, dry_run, rotate):
    folder = active(home, state)
    with closing(b.open_release(folder, state["owner"])) as db:
        check_scope(db, state)
        counts = b.read_json(folder / "release.json")["counts"]
    launch = state["next"][client]
    project, path, body, args = render(home, client, launch)
    b.check(not marker(home, client).exists(), "Disconnect this client first")
    b.check(not project.exists(), "Dedicated project path occupied. No existing config will be modified")
    revoke = command("disconnect", "--home", home, "--client", client)
    report = dict(format="builder-connection-v1", client=client, project=str(project), new_file=str(path),
                  scope="Entire reviewed snapshot, including derived records. A remote model may see excerpts.",
                  counts=counts, disconnect_argv=revoke)
    if dry_run:
        return dict(report, status="preview only", contents=body)
    # Consume launch ID before first write. Never reuse a revoked or orphaned launch.
    rotate(client)
    project.mkdir(mode=0o700)
    if client == "codex":
        path.parent.mkdir(mode=0o700)
    with path.open("xb") as out:
        out.write(body.encode("utf-8"))
    try:
        b.check(b.file_digest(path) == b.digest(body), "Config changed")
        b.save(marker(home, client), dict(owner=state["owner"], snapshot=state["current"],
               manifest=state["manifest"], client=client, launch=launch, config=b.digest(body)))
        probe(args, counts)
    except BaseException:
        disconnect(home, client)
        raise
    return dict(report, status="stdio verified, open the dedicated project in a fresh client session")
