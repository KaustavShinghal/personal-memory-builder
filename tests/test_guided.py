"""Synthetic setup, review and lifecycle exercises. Never open a desktop client."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import builder as b
import connections as con
import guided as g


class Guided(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "local café"
        self.raw = self.root / "input chats.json"
        shutil.copyfile(b.HERE / "examples" / "conversations.json", self.raw)

    def run_local(self, command, *options, lines=()):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(io.StringIO()), patch("builtins.input", side_effect=lines):
            g.main([command, "--home", str(self.home), *options])
        return output.getvalue()

    def private_fixture(self):
        self.home.mkdir(mode=0o700)
        (self.home / "writer.lock").write_bytes(b"1")
        g.save(self.home, dict(format=g.FORMAT, home=str(self.home), owner=g.uid(),
               sources=[dict(platform="chatgpt", path=str(self.raw))], pending=True,
               next={client: g.uid() for client in con.CLIENTS}, seen={}, allow={}, exclude=[],
               projects={}, current=None))
        self.run_local("review", "--counts-only", lines=["a 1", "x 2", "a 3", "b", "build"])

    def test_external_setup_counts_only_and_project(self):
        old = b.file_digest(self.raw)
        lines = ["yes", "y", "", "", "", "chatgpt", str(self.raw), "", "t", "v 1",
                 "a 1", "j 1", "Notebook", "x 2", "a 2", "q"]
        cmd = con.command("setup", "--home", self.home, "--counts-only")
        result = subprocess.run(cmd, cwd=self.root, encoding="utf-8", input="\n".join(lines)+"\n",
                                capture_output=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Harbor", result.stdout)
        self.assertNotIn("blue covers", result.stdout)
        self.assertNotIn("Notebook", result.stdout)
        self.assertNotIn(str(self.raw), result.stdout)
        state = g.load(self.home)
        self.assertTrue(state["pending"])
        self.assertEqual(state["projects"], {"harbor": "Notebook"})
        self.assertEqual(state["exclude"], ["held"])
        self.assertEqual(set(state["allow"]), {"harbor"})
        self.run_local("review", "--counts-only", lines=["b", "build"])
        self.assertEqual(json.loads(self.run_local("check"))["counts"]["chats"], 1)
        with patch.object(g, "terminal"):
            hits = self.run_local("check", "--search", lines=["amber covers", "missingkeyxyz", ""])
        self.assertIn("harbor/h3", hits)
        self.assertIn("No match", hits)
        self.assertEqual(b.file_digest(self.raw), old)

    def test_interactive_titles_and_preview_controls(self):
        self.home.mkdir(mode=0o700)
        rows = [dict(chat_id=str(i), platform="chatgpt", title="title\x1b[2J\n\u202e",
                     first=None, last=None, dated=1, changed=False, sha256="example", disposition="shared_hold")
                for i in range(g.PAGE + 1)]
        previews = {"0": [dict(text="message\x07\n", created=1700000000, role="user")]}
        state = dict(allow={}, exclude=[], projects={})
        output = io.StringIO()
        with redirect_stdout(output), patch("builtins.input", side_effect=[
                "n", "a 1", "p", "t", "v 1", "x 1", "a 1", "q"]):
            self.assertFalse(g.review_pages(self.home, state, rows, previews, False))
        data = output.getvalue()
        self.assertIn("Page 2/2", data)
        self.assertIn(r"title\x1b[2J\n\u202e", data)
        self.assertIn(r"message\x07\n", data)
        self.assertNotIn("\x1b", data)
        self.assertEqual(state["allow"], {str(g.PAGE): "example"})
        self.assertEqual(state["exclude"], ["0"])
        with patch.object(g, "pick", return_value=""), patch("builtins.input", side_effect=[
                "chatgpt", "", "chatgpt", f'"{self.raw}"', ""]), redirect_stdout(output):
            self.assertEqual(g.select_sources(self.home, False)[0]["path"], str(self.raw))

    def batch_fixture(self, total):
        self.home.mkdir(mode=0o700)
        rows = [dict(chat_id=str(i), platform="chatgpt", title=f"Story {i}",
                     first=1735689600, last=1735689600, dated=1, changed=False,
                     sha256=b.digest(str(i)), disposition="shared_hold",
                     turns=dict(selected=1, undated=0, masked=0, empty=0))
                for i in range(total)]
        state = dict(allow={}, exclude=[], projects={}, shared=False,
                     seen={r["chat_id"]: r["sha256"] for r in rows})
        previews = {r["chat_id"]: [{"text": "Private content"}] for r in rows}
        return state, rows, previews

    def batch_menu(self, fixture, responses, tty=True, counts_only=False):
        output = io.StringIO()
        with redirect_stdout(output), patch("builtins.input", side_effect=responses), \
                patch.object(output, "isatty", return_value=tty), patch.object(g.sys.stdin, "isatty", return_value=tty):
            self.assertFalse(g.review_pages(self.home, *fixture, counts_only))
        return output.getvalue()

    def test_batch_selects_only_reviewed_page_and_skips_flags(self):
        fixture = self.batch_fixture(2500)
        state, rows, previews = fixture
        rows[40]["disposition"] = "identity_or_topic_hold"
        rows[41]["changed"] = True
        state["exclude"].append("42")
        rows[43]["turns"]["masked"] = 1
        rows[44]["turns"]["undated"] = 1
        rows[45]["title"] = "chatgpt 45"
        rows[46]["estimated"] = True
        del previews["47"]
        rows[48]["disposition"] = "restricted_or_ambiguous_duplicate"
        data = self.batch_menu(fixture, ["size 40", "go 2", "go 64", "size 41", "go -1",
            "go " + "5"*5000, "t", "h 10", "batch", "mine 2 30", "q"])
        self.assertIn("Page 2/63", data)
        self.assertIn("Skip 1 identity_or_topic_hold", data)
        self.assertIn("Skip 2 changed", data)
        self.assertIn("Skip 3 excluded", data)
        self.assertIn("Skip 10 manually held", data)
        self.assertNotIn("Private content", data)
        self.assertEqual(set(state["allow"]), {str(i) for i in range(50, 80)})
        self.assertEqual(b.read_json(self.home / "state.json")["allow"], state["allow"])

    def test_batch_requires_titles_owner_terminal_and_confirmation(self):
        fixture = self.batch_fixture(9)
        state, rows, _ = fixture
        lines = ["t", "batch", "mine 1 8", "q"]
        self.batch_menu(fixture, lines, counts_only=True)
        self.batch_menu(fixture, lines, tty=False)
        self.batch_menu(fixture, ["batch", "mine 1 8", "t", "batch", "mine 1 9", "q"])
        for value in (True, None):
            state["shared"] = value
            self.batch_menu(fixture, lines)
        self.assertEqual(state["allow"], {})
        state["shared"] = False
        rows[0]["sha256"] = b.digest("edited")
        with redirect_stdout(io.StringIO()):
            g.reconcile(state, rows[:-1])
            g.reconcile(state, rows)
            g.reconcile(state, rows)
        data = self.batch_menu(fixture, ["size 9", "t", "batch", "mine 1 7", "q"])
        self.assertIn("Skip 1 changed or previously missing", data)
        self.assertIn("Skip 9 changed or previously missing", data)
        self.assertEqual(set(state["allow"]), {str(i) for i in range(1, 8)})

    def test_refresh_withdrawal_and_interruption(self):
        self.private_fixture()
        before = g.load(self.home)
        old = con.active(self.home, before)
        self.run_local("connect", "--client", "claude-code", "--approve-full")
        data = b.read_json(self.raw)
        data[0]["title"] = "Completely changed"
        data[2]["title"] = "Still excluded"
        self.raw.write_text(json.dumps(data), encoding="utf-8")
        with patch.object(b, "build", side_effect=OSError("no space")), self.assertRaises(SystemExit):
            self.run_local("refresh", "--counts-only", lines=["chatgpt", str(self.raw), "", "b", "build"])
        after = g.load(self.home)
        self.assertEqual(after["current"], before["current"])
        self.assertTrue(after["pending"])
        self.assertEqual(after["exclude"], ["held"])
        self.assertEqual(set(after["allow"]), {"orchard"})
        self.assertFalse(con.marker(self.home, "claude-code").exists())
        with self.assertRaises(SystemExit):
            self.run_local("connect", "--client", "claude-code", "--approve-full")
        self.run_local("review", "--counts-only", lines=["b", "build"])
        now = g.load(self.home)
        self.assertNotEqual(before["current"], now["current"])
        self.assertEqual(g.verify(self.home, now)["chats"], 1)
        self.assertTrue(old.exists())
        other = self.root / "copied"
        shutil.copytree(self.home, other)
        with self.assertRaises(ValueError):
            g.load(other)
        restored = self.root / "restored"
        b.restore(old, before["owner"], restored)
        with self.assertRaises(OSError):
            g.load(restored)

    def test_refresh_revokes_both_before_unsafe_project_cleanup(self):
        self.private_fixture()
        with patch.object(con, "probe"):
            projects = {client: json.loads(self.run_local("connect", "--client", client, "--approve-full"))
                        for client in con.CLIENTS}
        before = g.load(self.home)
        guards = {}
        for client in con.CLIENTS:
            launch = b.read_json(con.marker(self.home, client))["launch"]
            with patch.object(b, "serve") as server:
                con.serve(self.home, before, client, launch)
                guards[client] = server.call_args.kwargs["authorized"]
                self.assertTrue(guards[client]())
        (Path(projects["codex"]["project"]) / ".git").mkdir()
        disconnect = con.disconnect

        def observed(home, client):
            self.assertTrue(g.load(home)["pending"])
            self.assertFalse(any(valid() for valid in guards.values()))
            return disconnect(home, client)

        with patch.object(con, "disconnect", side_effect=observed):
            output = self.run_local("refresh", "--counts-only", lines=["chatgpt", str(self.raw), "", "q"])
        self.assertIn("revoked", output)
        self.assertTrue(Path(projects["codex"]["new_file"]).exists())
        self.assertFalse(Path(projects["claude-code"]["new_file"]).exists())
        after = g.load(self.home)
        self.assertTrue(after["pending"])
        for client in con.CLIENTS:
            self.assertNotEqual(before["next"][client], after["next"][client])
            self.assertFalse(con.marker(self.home, client).exists())
            self.assertFalse(guards[client]())

    def test_pending_blocks_undeletable_grant_and_other_revocation_proceeds(self):
        self.private_fixture()
        with patch.object(con, "probe"):
            for client in con.CLIENTS:
                self.run_local("connect", "--client", client, "--approve-full")
        launch = b.read_json(con.marker(self.home, "codex"))["launch"]
        before = g.load(self.home)
        with patch.object(b, "serve") as server:
            con.serve(self.home, before, "codex", launch)
            valid = server.call_args.kwargs["authorized"]
            self.assertTrue(valid())
        disconnect = con.disconnect

        def locked(home, client):
            if client == "codex":
                raise PermissionError()
            return disconnect(home, client)

        with patch.object(con, "disconnect", side_effect=locked), self.assertRaises(SystemExit):
            self.run_local("review", "--counts-only", lines=["q"])
        self.assertTrue(con.marker(self.home, "codex").exists())
        self.assertFalse(con.marker(self.home, "claude-code").exists())
        self.assertTrue(g.load(self.home)["pending"])
        self.assertFalse(valid())
        with self.assertRaises(ValueError):
            con.registered(self.home, g.load(self.home), "codex", launch)

    def test_generated_client_revocation_and_isolation(self):
        self.private_fixture()
        opt = ["--client", "codex"]
        preview = json.loads(self.run_local("connect", *opt, "--dry-run"))
        config = Path(preview["new_file"])
        self.assertFalse(config.exists())
        self.run_local("connect", *opt, "--approve-full")
        self.assertEqual(config.read_text(encoding="utf-8"), preview["contents"])
        sibling = config.parent / "other.txt"
        sibling.write_text("unchanged", encoding="utf-8")
        with self.assertRaises(SystemExit):
            self.run_local("connect", *opt, "--approve-full")
        other = json.loads(self.run_local("connect", "--client", "claude-code", "--approve-full"))
        self.assertEqual(len(json.loads(self.run_local("remove", "--dry-run"))["connected_projects"]), 2)
        old = b.read_json(con.marker(self.home, "codex"))["launch"]
        args = con.render(self.home, "codex", old)[-1]
        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8") as proc:
            request = '{"jsonrpc":"2.0","id":1,"method":"ping"}\n'
            proc.stdin.write(request)
            proc.stdin.flush()
            self.assertIn("result", json.loads(proc.stdout.readline()))
            self.run_local("disconnect", *opt)
            output, _ = proc.communicate(request, timeout=30)
            self.assertIn("error", json.loads(output))
        self.assertTrue(sibling.is_file())
        self.assertFalse(config.exists())
        self.run_local("test-connection", "--client", "claude-code")
        self.run_local("connect", *opt, "--approve-full")
        stale = subprocess.run(args, input=request, capture_output=True, encoding="utf-8", timeout=30)
        self.assertNotEqual(stale.returncode, 0)
        self.assertFalse(stale.stdout)
        modified = Path(other["new_file"])
        modified.write_text('{"changed": true}', encoding="utf-8")
        with self.assertRaises(SystemExit):
            self.run_local("test-connection", "--client", "claude-code")
        self.run_local("disconnect", "--client", "claude-code")
        self.assertTrue(modified.exists())
        self.assertFalse(con.marker(self.home, "claude-code").exists())
        state = g.load(self.home)
        launch = b.read_json(con.marker(self.home, "codex"))["launch"]
        with patch.object(b, "serve") as server:
            con.serve(self.home, state, "codex", launch)
            valid = server.call_args.kwargs["authorized"]
            self.assertTrue(valid())
            g.save(self.home, dict(state, pending=True))
            self.assertFalse(valid())

    def test_denied_without_tty_or_approval(self):
        with patch.object(g.sys.stdin, "isatty", return_value=False), self.assertRaises(SystemExit):
            self.run_local("setup")
        with self.assertRaises(SystemExit):
            self.run_local("connect", "--client", "codex")
        with self.assertRaises(SystemExit):
            self.run_local("remove")
        self.assertFalse(self.home.exists())

    def test_unrelated_files_and_stale_scope(self):
        self.home.mkdir(mode=0o700)
        marker = self.home / "codex.grant"
        marker.write_bytes(b"unrelated")
        with self.assertRaises(SystemExit):
            self.run_local("disconnect", "--client", "codex")
        self.assertEqual(marker.read_bytes(), b"unrelated")
        self.assertEqual(list(self.home.iterdir()), [marker])
        self.home = self.root / "fresh home"
        self.private_fixture()
        state = g.load(self.home)
        state["exclude"].append("harbor")
        g.save(self.home, state)
        with self.assertRaises(SystemExit):
            self.run_local("connect", "--client", "codex", "--approve-full")
        self.assertFalse(con.marker(self.home, "codex").exists())
        with self.assertRaises(SystemExit):
            self.run_local("check")


if __name__ == "__main__":
    unittest.main()
