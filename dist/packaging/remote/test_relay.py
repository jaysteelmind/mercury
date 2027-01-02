"""Integration coverage with a private tmux socket and throwaway workspaces."""

from contextlib import closing
import errno
import gzip
import hashlib
import json
import os
from http.client import HTTPConnection
from pathlib import Path
from datetime import datetime, timezone
import re
import relay
import secrets
import shlex
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from cutoff import Cutoff
from usage import Usage
from process_guard import ProcessGuard, process_record, signal_process
import signal


class UnixConnection(HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=5)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


class RelayTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="mercury-remote-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.tmux_command = ["tmux", "-f", "/dev/null", "-S", str(self.root / "tmux")]
        self.addCleanup(subprocess.run, [*self.tmux_command, "kill-server"], capture_output=True)
        self.token = secrets.token_urlsafe(36)
        token_file = self.root / "token"
        token_file.write_text(self.token)
        token_file.chmod(0o600)
        self.collab = self.root / "project"
        self.collab.mkdir()
        self.audit = self.root / "audit"
        (self.collab / "state").mkdir()
        (self.collab / "state" / "registration.json").write_text('{"lead":"symi"}')
        (self.collab / "state" / "team.json").write_text('{"lead":"claude-code"}')
        artifacts = self.collab / "artifacts"
        artifacts.mkdir()
        (artifacts / "report + notes.txt").write_text("Mercury report")
        (artifacts / "escape").symlink_to(token_file)
        (artifacts / ".private").write_text("private")
        self.tmux("new-session", "-d", "-s", "unrelated", "-n", "agents")
        self.first = self.session("mercury-alpha", "symi")
        self.second = self.session("mercury-beta", "codex")
        relay = self.root / "project" / "exports"
        relay.mkdir()
        self.port = 0
        process = subprocess.Popen([
            sys.executable, "-B", str(Path(__file__).with_name("relay.py")), "--port", "0",
            "--socket", str(self.root / "tmux"), "--token-file", str(token_file),
            "--audit-store", str(self.audit),
            "--assets", f"mercury-alpha={relay}",
        ], stdout=subprocess.PIPE, text=True, env={**os.environ, "XDG_CACHE_HOME": str(self.root / "cache")})
        self.addCleanup(self.stop_relay, process)
        self.relay_process = process
        first_line = process.stdout.readline()
        self.port = int(re.search(r":(\d+)\s*$", first_line)[1])

    @staticmethod
    def stop_relay(process):
        process.terminate()
        process.communicate(timeout=5)

    def tmux(self, *arguments):
        return subprocess.run([*self.tmux_command, *arguments], check=True,
                              capture_output=True, text=True).stdout.strip()

    def session(self, name, peer):
        pane = self.tmux("new-session", "-d", "-s", name, "-n", "agents", "-x", "100", "-y", "30",
                         "-e", f"MERCURY_SESSION={name}", "-e", f"MERCURY_COLLAB={self.collab}",
                         "-e", f"MERCURY_HOME={self.root}", "-e", f"MERCURY_PROJECT_ID={name}",
                         "-e", f"MERCURY_REPO={self.collab}",
                         "-e", "MERCURY_LAUNCH_ID=l-test-2026", "-P", "-F", "#{pane_id}", "cat")
        panel = self.tmux("split-window", "-v", "-t", pane, "-P", "-F", "#{pane_id}", "cat")
        colleague = self.tmux("split-window", "-h", "-t", pane, "-P", "-F", "#{pane_id}",
                              f"env MERCURY_AGENT={peer} cat")
        feed = self.tmux("split-window", "-h", "-t", panel, "-P", "-F", "#{pane_id}", "cat")
        for ident, title in zip((pane, colleague, panel, feed), ("claude-code", peer, "mercury-panel", "mercury-live")):
            self.tmux("select-pane", "-t", ident, "-T", title)
        return pane

    def request(self, route, *, token=True, input=None, headers=None, **query):
        address = "http://127.0.0.1:" + str(self.port) + "/v1/" + route + "?" + urlencode(query)
        headers = dict(headers or {})
        if token:
            headers["Authorization"] = "Bearer " + self.token
        body = json.dumps(input).encode() if input is not None else None
        with urlopen(Request(address, data=body, headers=headers), timeout=5) as response:
            if route == "file":
                return response.read()
            return json.load(response)

    def test_intervention_markers(self):
        marker = "[[MERCURY:ALARM]] Stop and inspect the failed check."
        def sample(body, prior=None, at=10, **extra):
            row = {"direction": "reply", "at": at, "text": body, **extra}
            return relay.latest_intervention("launch", "codex", [row], 5, prior)

        for body in ("", "ALARM", "Example\n" + marker, "> " + marker, "~~~\n" + marker,
                     marker + "\x1b", marker + "x" * 181, "[[MERCURY:ALERT]]   ", "[[MERCURY:CLEAR]] no"):
            self.assertIsNone(sample(body))
        for excluded in ({"direction": "prompt"}, {"direction": "peer"}, {"at": 1},
                         {"at": None}, {"embedded": True}, {"id": relay.CURRENT_QUESTION}):
            self.assertIsNone(sample(marker, **excluded))
        alarm = sample(marker + "\nPrivate details")
        self.assertEqual(alarm[1]["text"], "Stop and inspect the failed check.")
        self.assertEqual(sample(marker, alarm, id="other"), alarm)
        self.assertEqual(sample("progress", alarm, at=11), alarm)
        cleared = sample("[[MERCURY:CLEAR]]", alarm, at=12)
        self.assertEqual(sample(marker, cleared), (12, None))
        self.assertNotEqual(sample(marker, cleared, at=13)[1]["id"], alarm[1]["id"])

    def test_interventions_across_sessions(self):
        path = self.audit / "events" / datetime.now(timezone.utc).strftime("%Y/%m/%Y-%m-%d.ndjson")
        path.parent.mkdir(parents=True)
        def emit(source, body):
            with path.open("a") as stream:
                event = {"event_id": secrets.token_hex(8), "home": str(self.root), "project_id": "mercury-beta",
                         "launch_id": "l-test-2026", "kind": "agent-message", "source": {"kind": source},
                         "ts": datetime.now(timezone.utc).isoformat(), "content": {"inline": body}}
                print(json.dumps(event), file=stream)

        def wait_for(levels):
            for _ in range(50):
                records = {s["name"]: s for s in self.request("sessions")["sessions"]}
                self.assertEqual(records["mercury-alpha"]["signals"], [])
                beta = records["mercury-beta"]
                if [event["level"] for event in beta["signals"]] == levels:
                    self.assertEqual(self.request("snapshot", session=beta["id"])["signals"], beta["signals"])
                    return
                time.sleep(0.2)
            self.fail("Unexpected intervention levels")

        emit("claude-jsonl", "[[MERCURY:ALERT]] Choose a target.")
        emit("codex-rollout", "[[MERCURY:ALARM]] Confirm recovery plan.")
        wait_for(["ALARM", "ALERT"])
        emit("codex-rollout", "[[MERCURY:CLEAR]]")
        wait_for(["ALERT"])
        self.tmux("set-environment", "-t", "mercury-beta", "MERCURY_AUDIT", "0")
        wait_for([])

    def test_session_label_after_project_registration(self):
        target = "mercury-alpha"
        collab = self.root / "projects" / target
        collab.mkdir(parents=True)
        record = collab / "project.md"
        self.tmux("set-environment", "-t", target, "MERCURY_COLLAB", str(collab))
        self.tmux("set-environment", "-t", target, "MERCURY_PROJECT_NAME", "")
        self.tmux("set-environment", "-t", target, "MERCURY_REPO", str(collab))

        def current():
            return next(row for row in self.request("sessions")["sessions"] if row["name"] == target)

        initial = current()
        self.assertEqual(initial["project"], "")
        record.write_text(f"project_id: {target}\n\nproject_name: From brief\n")
        self.assertEqual(current(), initial)
        record.write_text("project_id: wrong\nproject_name: Wrong project\n")
        self.assertEqual(current(), initial)
        record.write_text(f"project_id: {target}\nproject_name: Research Notes\n\n# Brief\n")
        self.assertEqual(current(), {**initial, "project": "Research Notes"})
        self.tmux("set-environment", "-t", target, "MERCURY_PROJECT_NAME", "Named at launch")
        record.write_text(f"project_id: {target}\nproject_name: New Name\n")
        self.assertEqual(current(), {**initial, "project": "New Name"})
        other = record.rename(collab / "other.md")
        record.symlink_to(other)
        self.assertEqual(current(), {**initial, "project": "Named at launch"})
        self.tmux("set-environment", "-t", target, "MERCURY_PROJECT_NAME", "")
        self.tmux("set-environment", "-t", target, "MERCURY_REPO", str(self.root / "repo-folder"))
        self.assertEqual(current(), {**initial, "project": "repo-folder"})

    def test_sessions_and_pane_input(self):
        with self.assertRaises(HTTPError) as blocked:
            self.request("sessions", token=False, headers={"Tailscale-User-Login": "owner@example.org"})
        self.assertEqual(blocked.exception.code, 401)
        sessions = {record["name"]: record["id"] for record in self.request("sessions")["sessions"]}
        self.assertEqual(set(sessions), {"mercury-alpha", "mercury-beta"})
        alpha = sessions["mercury-alpha"]
        response = self.request("snapshot", session=alpha)
        self.assertEqual(response["lead"], "claude-code")
        self.assertEqual(response["taskAgent"], "claude-code")
        self.assertEqual([pane["role"] for pane in response["panes"]],
                         ["claude-code", "symi", "mercury-panel", "mercury-live"])
        self.tmux("select-pane", "-t", response["panes"][1]["id"], "-T", "A custom title")
        updated = self.request("snapshot", session=alpha)
        self.assertEqual(updated["panes"][1]["role"], "symi")
        beta = self.request("snapshot", session=sessions["mercury-beta"])
        self.assertEqual(beta["panes"][1]["role"], "codex")
        with self.assertRaises(HTTPError) as wrong_session:
            self.request("input", session=alpha, pane=self.second, input={"key": "Enter"})
        self.assertEqual(wrong_session.exception.code, 404)
        self.request("input", session=alpha, pane=self.first, input={"text": "Mercury ✓;", "enter": True})
        for _ in range(15):
            panes = self.request("snapshot", session=alpha, pane=self.first, history="1")["panes"]
            if "Mercury ✓;" in panes[0]["screen"]:
                break
            time.sleep(.1)
        self.assertIn("Mercury ✓;", panes[0]["screen"])
        self.assertNotIn("screen", panes[1])
        self.tmux("kill-session", "-t", "mercury-alpha")
        with self.assertRaises(HTTPError) as expired:
            self.request("snapshot", session=alpha)
        self.assertEqual(expired.exception.code, 404)

    def test_attachment_delivery(self):
        session = next(row["id"] for row in self.request("sessions")["sessions"] if row["name"] == "mercury-alpha")
        artifacts = self.collab / "artifacts"
        image = {"name": "photo 1.png", "data": "AP8D"}
        body = {"role": "claude-code", "text": "Review both files", "files": [image, image]}

        def submit(payload, pane=self.first, **options):
            return self.request("attachments", session=session, pane=pane, input=payload, **options)

        def reject(payload, status=400, **options):
            with self.assertRaises(HTTPError) as failure:
                submit(payload, **options)
            self.assertEqual(failure.exception.code, status)
            self.assertEqual(list(artifacts.glob("upload-*")), [])

        reject(body, 401, token=False)
        reject(body, 404, pane=self.second)
        reject(body, 409)  # Plain cat is not an agent.
        for bad in [None, [], [image] * 9, [dict(image, data="not base64")], [dict(image, data="")],
                    [image, dict(image, name="../escape")], [dict(image, name="file\nname")]]:
            reject(dict(body, files=bad))
        reject(dict(body, text="a" * 8192), 413)
        reject(dict(body, text="unsafe\x1b"))
        reject(dict(body, key="Enter"))
        artifacts.rename(self.collab / "old")
        artifacts.symlink_to(self.collab / "old", target_is_directory=True)
        reject(body, 404)
        artifacts.unlink()
        (self.collab / "old").rename(artifacts)
        agent = self.root / "claude"
        shutil.copy2(shutil.which("cat"), agent)
        self.tmux("respawn-pane", "-k", "-t", self.first, str(agent))
        self.tmux("select-pane", "-t", self.first, "-T", "claude-code")
        for _ in range(30):
            if self.tmux("display-message", "-p", "-t", self.first, "#{pane_current_command}") == "claude":
                break
            time.sleep(.02)
        reject(dict(body, role="codex"), 409)
        self.assertEqual(submit(body), {"ok": True})
        folder, = artifacts.glob("upload-*")
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        screen = self.tmux("capture-pane", "-p", "-J", "-t", self.first)
        for index in (1, 2):
            path = folder / f"{index}-photo_1.png"
            self.assertEqual(path.read_bytes(), b"\x00\xff\x03")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertIn(str(path), screen)
        self.assertIn("Review both files", screen)
        self.assertNotIn(image["data"], screen)
        self.assertEqual(submit(dict(body, text="")), {"ok": True})
        self.assertEqual(len(list(artifacts.glob("upload-*"))), 2)

    def test_running_agent_under_a_shell_is_available_to_mobile(self):
        session = next(record["id"] for record in self.request("sessions")["sessions"]
                       if record["name"] == "mercury-alpha")
        agent = self.root / "claude"
        shutil.copy2(shutil.which("sleep"), agent)
        self.tmux("respawn-pane", "-k", "-t", self.first, "bash --noprofile --norc")

        def snapshot():
            return next(pane for pane in self.request("snapshot", session=session, pane=self.first)["panes"]
                        if pane["id"] == self.first)

        self.assertEqual(snapshot()["status"], "Shell")
        command = shlex.join(["bash", "-c", f"{shlex.quote(str(agent))} 20; true"])
        self.tmux("respawn-pane", "-k", "-t", self.first, command)
        for _ in range(20):
            pane = snapshot()
            if pane["status"] == "Running":
                break
            time.sleep(.05)
        self.assertEqual((pane["status"], pane["command"]), ("Running", "claude"))
        self.assertEqual(self.tmux("display-message", "-p", "-t", self.first, "#{pane_current_command}"), "bash")

    def test_status_task_recipient_uses_single_mode_agent(self):
        team = self.collab / "state" / "team.json"
        team.write_text('{"lead":"claude-code","work_mode":"single","active_agent":"symi"}')
        session = next(record["id"] for record in self.request("sessions")["sessions"]
                       if record["name"] == "mercury-alpha")
        fresh = self.request("snapshot", session=session)
        status = next(pane["id"] for pane in fresh["panes"] if pane["role"] == "mercury-panel")
        snapshot = self.request("snapshot", session=session, pane=status)
        self.assertEqual(snapshot["lead"], "claude-code")
        self.assertEqual(snapshot["taskAgent"], "symi")

    def test_dashboard_saves_work_mode_and_lead_through_mercury_team(self):
        distribution = Path(__file__).resolve().parents[2]
        home = self.root / ".mercury"
        environment = {**os.environ, "HOME": str(self.root), "MERCURY_HOME": str(home),
                       "MERCURY_DISABLE_LOCAL_PROFILE": "1", "MERCURY_TELEMETRY_DISABLE": "1",
                       "MERCURY_CLAUDE_BIN": "/bin/true", "MERCURY_SYMI_BIN": "/bin/true",
                       "MERCURY_AUDIT": "0"}
        subprocess.run([distribution / "bin/mercury-init", home], env=environment, check=True, capture_output=True)
        project_result = subprocess.run([distribution / "bin/mercury", "add-project", "Mercury Alpha", self.collab],
                                        env=environment, capture_output=True, text=True)
        self.assertEqual(project_result.returncode, 0, project_result.stderr)
        project = home / "projects/mercury-alpha"
        for key, value in (("MERCURY_HOME", home), ("MERCURY_COLLAB", project)):
            self.tmux("set-environment", "-t", "mercury-alpha", key, str(value))
        session = next(record["id"] for record in self.request("sessions")["sessions"]
                       if record["name"] == "mercury-alpha")
        snapshot = self.request("snapshot", session=session)
        panel = next(pane["id"] for pane in snapshot["panes"] if pane["role"] == "mercury-panel")
        self.tmux("respawn-pane", "-k", "-t", panel, f": {shlex.quote(str(distribution / 'bin/mercury-panel'))} ; exec cat")
        team = self.request("dashboard", session=session)["team"]
        solo = self.request("dashboard", session=session,
                            input={"operation": "mode", "value": "symi", "revision": team["revision"]})
        self.assertEqual((solo["workMode"], solo["taskAgent"]), ("single", "symi"))
        self.assertEqual(self.request("snapshot", session=session)["taskAgent"], "symi")
        with self.assertRaises(HTTPError) as stale:
            self.request("dashboard", session=session,
                         input={"operation": "mode", "value": "dual", "revision": team["revision"]})
        self.assertEqual(stale.exception.code, 409)
        dual = self.request("dashboard", session=session,
                            input={"operation": "mode", "value": "dual", "revision": solo["revision"]})
        self.assertEqual(dual["workMode"], "dual")
        self.assertEqual(self.request("dashboard", session=session)["team"], dual)
        lead = self.request("dashboard", session=session,
                            input={"operation": "lead", "value": "symi", "revision": dual["revision"]})
        self.assertEqual((lead["lead"], lead["reviewer"], lead["taskAgent"]), ("symi", "claude-code", "symi"))
        self.assertEqual(self.request("snapshot", session=session)["team"], lead)
        status = subprocess.check_output([distribution / "bin/mercury-team", "status"],
                                         env={**environment, "MERCURY_COLLAB": str(project)})
        self.assertEqual(json.loads(status)["lead"], "symi")
        self.assertEqual(json.loads(status)["revision"], lead["revision"])
        changed = self.request("dashboard", session=session,
                               input={"operation": "lead", "value": "claude-code", "revision": lead["revision"]})
        self.assertEqual((changed["lead"], changed["reviewer"]), ("claude-code", "symi"))

    def test_tailscale_identity_requires_an_allowed_login_on_a_private_socket(self):
        listener = self.root / "relay.sock"
        login = "owner@example.org"
        command = [
            sys.executable, "-B", str(Path(__file__).with_name("relay.py")),
            "--socket", str(self.root / "tmux"), "--audit-store", str(self.audit),
        ]

        def start_identity_relay(path, *options):
            process = subprocess.Popen([*command, "--listen-unix", str(path), *options],
                                       stdout=subprocess.PIPE, text=True)
            self.addCleanup(self.stop_relay, process)
            self.assertIn("listening on unix:", process.stdout.readline())

        start_identity_relay(listener, "--tailscale-user", login)
        self.assertEqual(listener.stat().st_mode & 0o777, 0o600)
        duplicate = subprocess.run([*command, "--listen-unix", str(listener)],
                                   capture_output=True, text=True, timeout=5)
        self.assertIn("already listening on this socket", duplicate.stderr)

        def exchange(method, route, headers, body=None, *, path=listener):
            connection = UnixConnection(str(path))
            connection.request(method, "/v1/" + route, body=body, headers=headers)
            response = connection.getresponse()
            with response:
                return response.status, json.load(response)

        headers = {"Tailscale-User-Login": login}
        self.assertEqual(exchange("GET", "sessions", {})[0], 403)
        self.assertEqual(exchange("GET", "sessions", {"Tailscale-User-Login": "other@example.org"})[0], 403)
        self.assertEqual(exchange("GET", "sessions", {"Authorization": "Bearer " + self.token})[0], 403)
        result, data = exchange("GET", "sessions", headers)
        self.assertEqual(result, 200)
        alpha = next(session["id"] for session in data["sessions"] if session["name"] == "mercury-alpha")
        route = "input?" + urlencode({"session": alpha, "pane": self.first})
        body = json.dumps({"text": "Test from Tailscale", "enter": True})
        self.assertEqual(exchange("POST", route, {**headers, "Content-Type": "text/plain"}, body)[0], 403)
        self.assertEqual(exchange("POST", route, {
            **headers, "Content-Type": "application/json", "Origin": "https://other.example.org",
        }, body)[0], 403)
        self.assertEqual(exchange("POST", route, {**headers, "Content-Type": "application/json"}, body)[0], 200)

        public = self.root / "shared"
        public.mkdir()
        public.chmod(0o755)
        unsafe = subprocess.run([*command, "--listen-unix", str(public / "relay.sock")],
                                capture_output=True, text=True, timeout=5)
        self.assertIn("must be in a private", unsafe.stderr)

        generic = self.root / "generic.sock"
        start_identity_relay(generic)
        for user in (login, "another-tailnet-user@example.org"):
            self.assertEqual(exchange("GET", "sessions", {"Tailscale-User-Login": user}, path=generic)[0], 200)
        self.assertEqual(exchange("GET", "sessions", {}, path=generic)[0], 403)

    def test_reflow_preserves_logical_lines_and_cursor(self):
        sessions = {record["name"]: record["id"] for record in self.request("sessions")["sessions"]}
        alpha = sessions["mercury-alpha"]
        heading = "A deliberate line break follows"
        long_line = "The output can wrap past the Spark tmux width. " * 3 + "Done."
        self.tmux("respawn-pane", "-k", "-t", self.first,
                  "printf '%s\\n%s' " + shlex.join([heading, long_line]) + "; exec cat")
        for _ in range(15):
            reflowed = self.request("snapshot", session=alpha, pane=self.first, reflow="visible")["panes"][0]
            if long_line in reflowed["screen"]:
                break
            time.sleep(.1)
        self.assertTrue(reflowed["reflow"])
        self.assertIn(heading + "\n" + long_line, reflowed["screen"])
        self.assertEqual(reflowed["cursor"], {"row": 1, "column": len(long_line)})
        legacy = self.request("snapshot", session=alpha, pane=self.first)["panes"][0]
        self.assertNotIn(long_line, legacy["screen"])
        self.assertNotIn("reflow", legacy)

    def test_terminal_history_is_not_truncated_to_300_lines(self):
        session = next(item["id"] for item in self.request("sessions")["sessions"]
                       if item["name"] == "mercury-alpha")
        script = "for n in $(seq 1 750); do printf 'history-%04d\\n' \"$n\"; done; exec cat"
        self.tmux("respawn-pane", "-k", "-t", self.first, script)
        for _ in range(30):
            if "history-0750" in self.tmux("capture-pane", "-p", "-t", self.first):
                break
            time.sleep(.05)
        for options in ({}, {"reflow": "agents"}):
            pane = self.request("snapshot", session=session, pane=self.first, history="1", **options)["panes"][0]
            self.assertIn("history-0001", pane["screen"])
            self.assertIn("history-0750", pane["screen"])
        echo = self.request("input", session=session, pane=self.first,
                            input={"text": "x", "echo": "history"})["pane"]
        self.assertIn("history-0001", echo["screen"])
        self.assertGreater(echo["cursor"]["row"], 300)
        visible = self.request("snapshot", session=session, pane=self.first, reflow="visible")["panes"][0]
        self.assertNotIn("history-0001", visible["screen"])

    def test_input_echo_returns_the_shells_actual_screen(self):
        session = next(item["id"] for item in self.request("sessions")["sessions"]
                       if item["name"] == "mercury-alpha")
        self.tmux("respawn-pane", "-k", "-t", self.first,
                  "env PS1='echo-test> ' PROMPT_COMMAND= bash --noprofile --norc -i")
        for _ in range(40):
            if "echo-test>" in self.tmux("capture-pane", "-p", "-t", self.first):
                break
            time.sleep(.025)
        else:
            self.fail("Shell prompt did not appear")
        typed = "printf 'shell echo'"
        response = self.request("input", session=session, pane=self.first,
                                input={"text": typed, "echo": "visible"})
        pane = response["pane"]
        self.assertTrue(response["ok"])
        self.assertEqual(pane["id"], self.first)
        self.assertIn("echo-test> " + typed, pane["screen"])
        self.assertTrue(pane["reflow"])
        self.assertIsNotNone(pane["cursor"])
        self.assertNotIn("messages", pane)
        self.assertNotIn("usage", pane)

        hidden_input = ("import os,sys,tty; tty.setraw(0); os.write(1,b'READING\\r\\n'); "
                        "sys.stdin.buffer.readline()")
        self.tmux("respawn-pane", "-k", "-t", self.first, shlex.join([sys.executable, "-c", hidden_input]))
        for _ in range(40):
            if "READING" in self.tmux("capture-pane", "-p", "-t", self.first):
                break
            time.sleep(.025)
        else:
            self.fail("The no-echo prompt did not appear")
        response = self.request("input", session=session, pane=self.first,
                                input={"text": "hidden-test-input", "echo": "visible"})
        self.assertNotIn("hidden-test-input", response["pane"]["screen"])

    def test_code_review_reports_working_tree_changes_and_scopes_files(self):
        def git(*args):
            return subprocess.run(["git", "-C", str(self.collab), *args], check=True, capture_output=True)

        git("init", "-q")
        tracked = self.collab / "agent + notes.py"
        tracked.write_text("print('original')\n")
        git("add", "--", tracked.name)
        git("-c", "user.name=Mercury Test", "-c", "user.email=test@example.org",
            "commit", "-qm", "Initial file")
        tracked.write_text("print('updated')\n")
        new = self.collab / "new.py"
        new.write_text("answer = 42\n")
        outside = self.collab / "outside.py"
        outside.symlink_to(self.root / "token")

        session = next(record["id"] for record in self.request("sessions")["sessions"]
                       if record["name"] == "mercury-alpha")
        entries = self.request("changes", session=session)["files"]
        changes = {entry["path"]: entry["status"] for entry in entries}
        self.assertEqual(changes[tracked.name], "M")
        self.assertEqual(changes[new.name], "?")
        self.assertIn("-print('original')\n+print('updated')", self.request("changes", session=session, path=tracked.name)["diff"])
        self.assertIn("+answer = 42", self.request("changes", session=session, path=new.name)["diff"])
        self.assertEqual(self.request("changes", session=session, base="parent")["base"], "Git HEAD")
        for invalid in ("../token", outside.name, ".git/config"):
            with self.assertRaises(HTTPError) as error:
                self.request("changes", session=session, path=invalid)
            self.assertEqual(error.exception.code, 404)

    def test_review_scopes_follow_the_task_worktree_and_share_vscode_baseline(self):
        repo = self.root / "scope-repo"
        repo.mkdir()
        def git(path, *args):
            return subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True).stdout.decode().strip()
        def commit(path, name, text):
            (path / name).write_text(text)
            git(path, "add", name)
            git(path, "-c", "user.name=Test", "-c", "user.email=t@example.org", "commit", "-qm", name)
            return git(path, "rev-parse", "HEAD")
        git(repo, "init", "-qb", "main")
        commit(repo, "root.txt", "root\n")
        git(repo, "switch", "-qc", "tasks")
        start = commit(repo, "prior-task.txt", "unrelated earlier task\n")
        work = self.root / "task worktree"
        git(repo, "worktree", "add", "-qb", "task-one", str(work), "tasks")
        first = commit(work, "first.txt", "task commit one\n")
        commit(work, "second.txt", "task commit two\n")
        (work / "second.txt").write_text("task commit two plus current edits\n")
        (work / "new.txt").write_text("untracked\n")
        self.tmux("set-environment", "-t", "mercury-alpha", "MERCURY_REPO", str(repo))
        workflow = {"task": {"id": "T-1", "launch": "l-test-2026", "status": "active"}}
        (self.collab / "state/workflow.json").write_text(json.dumps(workflow))
        handoff = f"task_id: T-1\nworking_tree: {work}\nbranch: task-one (local changes)\n"
        (self.collab / "HANDOFF.md").write_text(handoff)
        session = next(s["id"] for s in self.request("sessions")["sessions"] if s["name"] == "mercury-alpha")
        before = git(work, "status", "--porcelain")
        task = self.request("changes", session=session, base="task")
        self.assertEqual(task["scope"], "task")
        self.assertEqual(task["project"], str(work))
        self.assertIn(start[:8], task["base"])
        documents = self.request("assets", session=session, scope="task")
        self.assertEqual({entry["name"] for entry in documents["entries"]}, {"first.txt", "second.txt", "new.txt"})
        self.assertIn(start[:8], documents["notice"])
        item = next(entry for entry in documents["entries"] if entry["name"] == "first.txt")
        self.assertEqual(self.request("file", session=session, scope="task", path=item["path"]), b"task commit one\n")
        self.assertEqual({f["path"] for f in task["files"]}, {"first.txt", "second.txt", "new.txt"})
        branch = self.request("changes", session=session, base="branch")
        self.assertEqual(branch["base"], "tasks")
        live = self.request("changes", session=session, base="uncommitted")
        self.assertEqual({f["path"] for f in live["files"]}, {"second.txt", "new.txt"})
        diff = self.request("changes", session=session, base="uncommitted", path="second.txt", context=live["context"])
        self.assertIn("-task commit two", diff["diff"])
        code = self.request("review", session=session, base="uncommitted", path="second.txt", context=live["context"], input={})
        self.assertEqual(Path(code["original"]).read_text(), "task commit two\n")
        self.assertEqual(code["modified"], str(work / "second.txt"))
        self.assertEqual(code["project"], str(work))
        self.assertEqual(git(work, "status", "--porcelain"), before)
        # An explicit baseline can narrow a task further, without hiding branch commits.
        (self.collab / "HANDOFF.md").write_text(handoff + f"review_base: {first}\n")
        narrowed = self.request("changes", session=session, base="task")
        self.assertEqual({entry["name"] for entry in self.request("assets", session=session, scope="task")["entries"]},
                         {"second.txt", "new.txt"})
        self.assertEqual({f["path"] for f in narrowed["files"]}, {"second.txt", "new.txt"})
        with self.assertRaises(HTTPError) as stale:
            self.request("review", session=session, base="task", path="second.txt", context=task["context"], input={})
        self.assertEqual(stale.exception.code, 409)
        (self.collab / "HANDOFF.md").write_text(handoff.replace("T-1", "OTHER"))
        with self.assertRaises(HTTPError) as missing:
            self.request("changes", session=session, base="task")
        self.assertEqual(missing.exception.code, 409)
        foreign = self.root / "other-repo"
        foreign.mkdir()
        git(foreign, "init", "-qb", "task-one")
        commit(foreign, "secret.txt", "not part of this project\n")
        (self.collab / "HANDOFF.md").write_text(handoff.replace(str(work), str(foreign)))
        with self.assertRaises(HTTPError) as wrong:
            self.request("changes", session=session, base="task")
        self.assertEqual(wrong.exception.code, 409)

    def test_provisional_review_uses_only_the_bound_launch_and_task(self):
        name = "mercury-alpha"
        session = next(s["id"] for s in self.request("sessions")["sessions"] if s["name"] == name)
        self.tmux("set-environment", "-t", name, "MERCURY_REPO", "")
        repo = self.root / "actual checkout"
        repo.mkdir()

        def git(*args):
            return subprocess.check_output(["git", "-C", str(repo), "-c", "user.name=Test",
                                            "-c", "user.email=test@example.org", *args], text=True).strip()

        git("init", "-qb", "staging")
        git("commit", "--allow-empty", "-qm", "base")
        git("switch", "-qc", "shared")
        (repo / "previous").write_text("older task\n")
        git("add", "previous")
        git("commit", "-qm", "previous task")
        binding = dict(launch="l-test-2026", root=str(repo), id="P-03", branch="shared",
                       base=git("rev-parse", "HEAD"), parent="staging")
        (repo / "current").write_text("new task\n")
        handoff = self.collab / "HANDOFF.md"
        handoff.write_text(f"task_id: P-03\nworking_tree: {repo}\nbranch: shared (local)\n")

        def bind(**updates):
            self.tmux("set-option", "-t", name, "@mercury-remote-review", json.dumps({**binding, **updates}))

        def changes(scope):
            return self.request("changes", session=session, base=scope)

        with self.assertRaises(HTTPError):
            changes("task")  # Handoff alone cannot select an arbitrary repository.
        bind(launch="previous")
        with self.assertRaises(HTTPError):
            changes("branch")
        bind()
        task = changes("task")
        self.assertEqual([f["path"] for f in task["files"]], ["current"])
        self.assertEqual(task["project"], str(repo))
        self.assertIn(binding["base"][:8], task["base"])
        self.assertEqual({f["path"] for f in changes("branch")["files"]}, {"previous", "current"})
        self.assertEqual([f["path"] for f in changes("uncommitted")["files"]], ["current"])
        diff = self.request("changes", session=session, base="task", path="current", context=task["context"])
        self.assertIn("+new task", diff["diff"])
        handoff.write_text(handoff.read_text().replace("P-03", "P-04"))
        with self.assertRaises(HTTPError):
            changes("task")
        bind(branch="unrelated")
        with self.assertRaises(HTTPError):
            changes("branch")

    def test_vscode_compares_committed_and_live_files_with_the_parent_repo(self):
        repo = self.root / "session worktree"

        def git(*args):
            return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True).stdout

        def commit(message, *files):
            git("add", "-A", "--", *files)
            git("-c", "user.name=Mercury Test", "-c", "user.email=test@example.org", "commit", "-qm", message)

        session = next(record["id"] for record in self.request("sessions")["sessions"]
                       if record["name"] == "mercury-alpha")
        with self.assertRaises(HTTPError) as missing:
            self.request("review", session=session, input={})
        self.assertEqual(missing.exception.code, 409)
        self.assertIn("no Git worktree", missing.exception.read().decode())

        repo.mkdir()
        record = self.root / "projects" / "mercury-alpha"
        record.mkdir(parents=True)
        (record / "project.md").write_text("state: ready\nrepo_dir: $MERCURY_HOME/session worktree\n\n# Project brief\n")
        self.tmux("set-environment", "-t", "mercury-alpha", "MERCURY_COLLAB", str(record))
        self.tmux("set-environment", "-t", "mercury-alpha", "-u", "MERCURY_REPO")
        self.assertEqual(self.request("snapshot", session=session, reflow="agents")["projectPath"], str(repo))

        git("init", "-qb", "main")
        git("remote", "add", "origin", "git@github.com:example/working-fork.git")
        git("remote", "add", "upstream", "https://github.com/example/parent.git")
        code = repo / "agent + review.py"
        deleted = repo / "obsolete.py"
        code.write_text("value = 'parent'\n")
        deleted.write_text("value = 'obsolete'\n")
        commit("Parent", code.name, deleted.name)
        parent = git("rev-parse", "HEAD").strip().decode()
        git("switch", "-qc", "agent-work")
        code.write_text("value = 'mercury commit'\n")
        deleted.unlink()
        commit("Mercury work", code.name, deleted.name)
        git("update-ref", "refs/remotes/origin/main", "HEAD")
        git("switch", "-q", "main")
        (repo / "upstream-only.py").write_text("value = 'unrelated parent update'\n")
        commit("Parent moved", "upstream-only.py")
        git("update-ref", "refs/remotes/upstream/main", "HEAD")
        git("symbolic-ref", "refs/remotes/upstream/HEAD", "refs/remotes/upstream/main")
        git("switch", "-q", "agent-work")
        untracked = repo / "new.py"
        untracked.write_text("value = 'new file'\n")
        code.write_text("value = 'mercury commit plus live edits'\n")
        now = time.time()
        os.utime(code, (now + 1, now + 1))
        changes = self.request("changes", session=session, base="parent")
        self.assertEqual(changes["base"], "upstream/main")
        self.assertEqual(changes["githubURL"], "https://github.com/example/working-fork/tree/agent-work")
        git("config", "branch.agent-work.pushRemote", "upstream")
        self.assertEqual(self.request("changes", session=session, base="parent")["githubURL"],
                         "https://github.com/example/parent/tree/agent-work")
        self.assertEqual({row["path"]: row["status"] for row in changes["files"]},
                         {code.name: "M", deleted.name: "D", untracked.name: "?"})
        comparison = self.request("changes", session=session, base="parent", path=code.name)
        self.assertIn("-value = 'parent'\n+value = 'mercury commit plus live edits'\n", comparison["diff"])
        deleted_comparison = self.request("changes", session=session, base="parent", path=deleted.name)
        self.assertIn("-value = 'obsolete'", deleted_comparison["diff"])
        untracked.write_text("print('new file')")
        new_comparison = self.request("changes", session=session, base="parent", path=untracked.name)
        self.assertTrue(new_comparison["diff"].endswith("+print('new file')\n\\ No newline at end of file\n"))
        result = self.request("review", session=session, input={})
        self.assertEqual(result["project"], str(repo))
        self.assertEqual(result["parent"], "upstream/main")
        self.assertEqual(set(result["files"]), {code.name, untracked.name, deleted.name})
        self.assertEqual(result["selected"], code.name)
        self.assertEqual(result["modified"], str(code))
        baseline = Path(result["original"])
        self.assertIn(parent[:8], baseline.name)
        self.assertEqual(baseline.read_text(), "value = 'parent'\n")
        self.assertEqual(baseline.stat().st_mode & 0o777, 0o400)
        self.assertEqual(code.read_text(), "value = 'mercury commit plus live edits'\n")
        self.tmux("set-environment", "-t", "mercury-alpha", "MERCURY_REPO", str(record))
        new_diff = self.request("review", session=session, path=untracked.name, input={})
        self.assertEqual(new_diff["modified"], str(untracked))
        self.assertEqual(Path(new_diff["original"]).read_bytes(), b"")
        deletion = self.request("review", session=session, path=deleted.name, input={})
        self.assertEqual(Path(deletion["original"]).read_text(), "value = 'obsolete'\n")
        self.assertEqual(Path(deletion["modified"]).read_bytes(), b"")
        self.assertFalse(deleted.exists())

        git("symbolic-ref", "--delete", "refs/remotes/upstream/HEAD")
        git("update-ref", "-d", "refs/remotes/upstream/main")
        git("update-ref", "-d", "refs/remotes/origin/main")
        git("branch", "-D", "main")
        local_changes = self.request("changes", session=session, base="parent", path=code.name)
        local_review = self.request("review", session=session, path=code.name, input={})
        self.assertEqual(local_changes["base"], "Git HEAD")
        self.assertEqual(local_review["parent"], local_changes["base"])
        self.assertEqual(local_review["modified"], str(code))
        self.assertEqual(Path(local_review["original"]).read_text(), "value = 'mercury commit'\n")

    def test_transcript_is_bound_to_project_and_launch(self):
        now = datetime.now(timezone.utc)
        day = now.strftime("%Y/%m/%Y-%m-%d.ndjson")
        events = self.audit / "events" / day
        events.parent.mkdir(parents=True)
        initial = {"lead": "claude-code", "reviewer": "symi"}
        reassigned = {"lead": "symi", "reviewer": "claude-code"}
        changed_at = now.replace(hour=12, minute=30, second=0, microsecond=0).isoformat()
        (self.collab / "state" / "registration.json").write_text(json.dumps(initial))
        (self.collab / "state" / "team.json").write_text(json.dumps({
            **reassigned, "history": [{**reassigned, "updated": changed_at}],
        }))
        fixture = []
        for index, (project, launch, role, output) in enumerate([
            ("mercury-alpha", "l-test-2026", "claude-jsonl", "Current Claude response"),
            ("mercury-alpha", "l-test-2026", "symi-rollout", "Current Symi response"),
            ("mercury-alpha", "l-previous", "claude-jsonl", "Previous launch"),
            ("mercury-beta", "l-test-2026", "codex-rollout", "Current Codex response"),
        ]):
            fixture.append(json.dumps({
                "event_id": str(index), "home": str(self.root), "project_id": project, "launch_id": launch,
                "kind": "agent-message", "source": {"kind": role}, "content": {"inline": output},
                "ts": now.replace(hour=12 + index, minute=0, second=0, microsecond=0).isoformat(),
            }))
        events.write_text("\n".join(fixture) + "\n")
        sessions = {record["name"]: record["id"] for record in self.request("sessions")["sessions"]}
        alpha = self.request("snapshot", session=sessions["mercury-alpha"], reflow="agents")
        self.assertEqual(alpha["projectPath"], str(self.collab))
        self.assertEqual([message["text"] for message in alpha["panes"][0]["messages"]], ["Current Claude response"])
        self.assertEqual([message["text"] for message in alpha["panes"][1]["messages"]], ["Current Symi response"])
        self.assertEqual(alpha["team"]["lead"], "symi")
        for index, expected in enumerate((initial, reassigned)):
            message = alpha["panes"][index]["messages"][0]
            self.assertEqual({key: message[key] for key in expected}, expected)
        beta = self.request("snapshot", session=sessions["mercury-beta"], reflow="agents")
        self.assertNotIn("messages", beta["panes"][0])
        self.assertEqual([message["text"] for message in beta["panes"][1]["messages"]], ["Current Codex response"])
        with gzip.open(events.with_suffix(".ndjson.gz"), "wb") as archived:
            archived.write(events.read_bytes())
        events.unlink()
        restored = self.request("snapshot", session=sessions["mercury-alpha"], reflow="agents")
        self.assertEqual(restored["panes"][0]["messages"], alpha["panes"][0]["messages"])
        self.assertEqual(restored["panes"][1]["messages"], alpha["panes"][1]["messages"])

    def test_sent_prompts_are_visible_once_when_the_audit_catches_up(self):
        sessions = {item["name"]: item["id"] for item in self.request("sessions")["sessions"]}
        alpha, beta = sessions["mercury-alpha"], sessions["mercury-beta"]

        def snapshot(session=alpha):
            return self.request("snapshot", session=session, reflow="agents")["panes"]

        self.request("input", session=alpha, pane=self.first, input={"text": "Unsent paste", "paste": True})
        self.assertNotIn("messages", snapshot()[0])
        with self.assertRaises(HTTPError):
            self.request("input", session=alpha, pane=self.first, input={"text": "Rejected\0", "enter": True})
        self.assertNotIn("messages", snapshot()[0])

        text = "First line\nSecond line"
        for _ in range(2):
            self.request("input", session=alpha, pane=self.first, input={"text": text, "paste": True, "enter": True})
        panes = snapshot()
        sent = panes[0]["messages"]
        self.assertEqual([message["text"] for message in sent], [text, text])
        self.assertTrue(all(message["direction"] == "prompt" and message["operator"] for message in sent))
        self.assertNotIn("messages", panes[1])
        self.assertNotIn("messages", snapshot(beta)[0])

        day = datetime.now(timezone.utc).strftime("%Y/%m/%Y-%m-%d.ndjson")
        events = self.audit / "events" / day
        events.parent.mkdir(parents=True)
        audit = []
        for name, kind, at, body in (
            ("earlier", "operator-prompt", sent[0]["at"] - 240, text),
            ("echo-one", "agent-input", sent[0]["at"], text.replace("\n", "\r\n")),
            ("echo-two", "operator-prompt", sent[1]["at"], text),
            ("reply", "agent-message", sent[1]["at"] + 1, "After both prompts"),
        ):
            audit.append(json.dumps({"event_id": name, "home": str(self.root), "project_id": "mercury-alpha",
                                     "launch_id": "l-test-2026", "kind": kind, "source": {"kind": "claude-jsonl"},
                                     "ts": datetime.fromtimestamp(at, timezone.utc).isoformat(), "content": {"inline": body}}))
        events.write_text("\n".join(audit) + "\n")
        received = snapshot()[0]["messages"]
        self.assertEqual([message["id"] for message in received], ["earlier", sent[0]["id"], sent[1]["id"], "reply"])
        self.assertEqual(received[1:3], sent)

    def test_claude_paste_echoes_match_once_per_send(self):
        from transcript import Transcript
        tr = Transcript(self.audit)
        text = "Here’s the output\n  second line  "
        wrapped = f'\n\n<pasted_content id="764e">\n{text}\n</pasted_content id="764e">\n'
        native = {"id": "claude-test", "direction": "prompt", "operator": True, "at": 11, "text": wrapped}
        audit = {**native, "id": "audit-test", "text": wrapped.encode().decode("latin-1")}

        def merge(*rows):
            return tr.with_sent_prompts(list(rows), "s", "%1")

        self.assertEqual(merge(native), [native])
        tr.remember_prompt("s", "%1", text, 10)
        sent, = merge()
        for body in (wrapped, wrapped.replace("\n", "\r\n"), audit["text"], text.encode().decode("latin-1")):
            with self.subTest(body=body):
                self.assertEqual(merge({**native, "text": body}), [sent])
        self.assertEqual(merge(*tr.with_native_messages([audit], [native])), [sent])
        for separate in ({**native, "direction": "reply"}, {**native, "at": 131},
                         {**native, "text": wrapped.replace("764e", "abcd", 1)},
                         {**native, "text": wrapped + "extra"}, {**native, "text": wrapped[:-5]}):
            self.assertEqual(merge(separate), [sent, separate])
        tr.remember_prompt("s", "%1", text, 12)
        self.assertEqual(merge(native, {**native, "at": 13, "id": "claude-repeat"}), merge())
        self.assertEqual([row["text"] for row in merge()], [text, text])

    def test_claude_paste_expands_tabs_without_changing_sent_text(self):
        from transcript import Transcript
        tr = Transcript(self.audit)
        text = "Here’s a table\nfirst\t\tvalue\nnext\titem"
        spaces = text.replace("\t", "    ")
        wrapped = f'\n\n<pasted_content id="f747">\n{spaces}\n</pasted_content id="f747">\n'
        echo = {"id": "claude-test", "direction": "prompt", "operator": True, "at": 11, "text": wrapped}
        tr.remember_prompt("s", "%1", text, 10)

        def merge(*rows):
            return tr.with_sent_prompts(list(rows), "s", "%1")

        sent, = merge()
        for body in (wrapped, wrapped.replace(spaces, text), wrapped.encode().decode("latin-1")):
            with self.subTest(body=body):
                self.assertEqual(merge({**echo, "text": body}), [sent])
        self.assertEqual(sent["text"], text)
        for body in (spaces, wrapped.replace("    ", "   ", 1), wrapped.replace("f747", "aaaa", 1)):
            separate = {**echo, "text": body}
            self.assertEqual(merge(separate), [sent, separate])
        tr.remember_prompt("s", "%1", spaces, 15)
        plain = {**echo, "id": "second", "text": spaces, "at": 16}
        self.assertEqual([m["text"] for m in merge(echo, plain)], [text, spaces])

    def test_conversation_shows_peer_handoffs_in_both_agent_panes(self):
        session = next(record["id"] for record in self.request("sessions")["sessions"]
                       if record["name"] == "mercury-beta")
        now = datetime.now(timezone.utc)
        handoff = f"from: claude-code\nto: codex\ntask: Review the patch\nnext: Check cancellation.\nupdated: {now.isoformat()}\n"
        (self.collab / "HANDOFF.md").write_text(handoff)
        event = {"event_id": "same-handoff", "home": str(self.root), "project_id": "mercury-beta", "kind": "baton",
                 "source": {"kind": "collab-snapshot"}, "labels": {"path": "HANDOFF.md"}, "content": {"inline": handoff}}
        events = self.audit / "events" / now.strftime("%Y/%m/%Y-%m-%d.ndjson")
        events.parent.mkdir(parents=True)
        events.write_text(json.dumps(event) + "\n")
        panes = self.request("snapshot", session=session, reflow="agents")["panes"]
        for pane in panes[:2]:
            message, = pane["messages"]
            self.assertEqual((message["direction"], message["from"], message["to"]), ("peer", "claude-code", "codex"))
            self.assertEqual(message["text"], "Review the patch\nCheck cancellation.")
            self.assertEqual(message["at"], now.timestamp())

    def test_conversation_pairs_suppressed_notes_only_with_unique_launch_receipts(self):
        session = next(row["id"] for row in self.request("sessions")["sessions"] if row["name"] == "mercury-beta")
        now = datetime.now(timezone.utc)
        events = self.audit / "events" / now.strftime("%Y/%m/%Y-%m-%d.ndjson")
        events.parent.mkdir(parents=True)
        base = {"home": str(self.root), "project_id": "mercury-beta"}

        def stamp(offset):
            return datetime.fromtimestamp(now.timestamp() + offset, timezone.utc).isoformat()

        def note(offset, body):
            return {**base, "kind": "handoff", "source": {"kind": "collab-snapshot"},
                    "labels": {"path": "log/handoff.codex.md"}, "content": {"inline": f"{stamp(offset)} codex: {body}"}}

        def receipt(offset):
            return {**base, "launch_id": "l-test-2026", "ts": stamp(offset), "kind": "mercury-dispatch",
                    "source": {"kind": "mercury-journal"}, "labels": {"outcome": "assignment-suppressed"},
                    "content": {"inline": "assignment-suppressed agent=claude-code label=peer update from codex transport=peer"}}

        rows = [receipt(2), receipt(2), note(0, "PRESENCE op-prompt: internal"),
                note(0, "Check the result."), note(0, "Check the result."),
                {**note(0, "Unrelated"), "project_id": "mercury-alpha"},
                {**note(0, "Wrong path"), "labels": {"path": "log/handoff.claude-code.md"}},
                note(20, "Other launch"), {**receipt(23), "launch_id": "wrong"},
                note(40, "Ambiguous"), note(41, "Also possible"), receipt(43),
                note(60, "Too late"), receipt(71), note(90, "Two recipients"), receipt(92), receipt(94),
                note(110, "Invalid"), {**receipt(111), "content": {"inline": "transport=peer"}},
                note(130, "Previous launch"), {**receipt(132), "source": {"kind": "dispatch-log"}}]
        events.write_text("\n".join(map(json.dumps, rows)) + "\n")
        for pane in self.request("snapshot", session=session, reflow="agents")["panes"][:2]:
            message, = pane["messages"]
            self.assertEqual((message["direction"], message["from"], message["to"]), ("peer", "codex", "claude-code"))
            self.assertEqual(message["delivery"], "suppressed")
            self.assertIn("Automatic delivery suppressed", message["text"])
            self.assertTrue(message["text"].endswith("Check the result."))
            self.assertEqual(message["at"], now.timestamp())
        with events.open("a") as handle:
            handle.write(json.dumps(note(0, "Another possible match")) + "\n")
        for pane in self.request("snapshot", session=session, reflow="agents")["panes"][:2]:
            self.assertFalse(pane.get("messages"))

    def test_claude_conversation_shows_native_replies_before_audit_catches_up(self):
        session = next(record["id"] for record in self.request("sessions")["sessions"]
                       if record["name"] == "mercury-alpha")
        native_id = "12345678-1234-4123-8123-123456789abc"
        launch = "l-test-2026"
        config = self.root / "claude-config"
        directory = config / "projects" / "project"
        directory.mkdir(parents=True)
        self.tmux("set-environment", "-t", "mercury-alpha", "CLAUDE_CONFIG_DIR", str(config))
        (self.collab / "state/conversations.tsv").write_text(
            f"{native_id}\tclaude-code\tmercury-alpha\t{self.collab}\t{launch}\t2026-12-01T00:00:00Z\n")
        native = directory / (native_id + ".jsonl")
        audit = self.collab / "state/audit"
        audit.mkdir()
        (audit / "wake-digests").write_text(hashlib.sha256(b"Internal wake").hexdigest() + "\n")

        now = time.time()

        def row(key, content, **fields):
            at = now + (key if isinstance(key, int) else 0)
            parsed = datetime.fromtimestamp(at, timezone.utc)
            return {"uuid": str(key), "sessionId": native_id, "type": "assistant", "timestamp": parsed.isoformat(),
                    "message": {"content": content}, **fields}

        def text(body):
            return [{"type": "text", "text": body}]

        prompt = {"type": "user", "origin": {"kind": "human"}, "promptSource": "typed"}
        old = row(0, text("Previous launch"), timestamp="2026-12-01T00:00:00Z")
        reply = row(2, text("Real answer") + [{"type": "tool_use", "name": "Read"}])
        repeat = row(3, text("Real answer"))
        records = [old, row(1, "Your question", **prompt), reply, repeat,
                   row(4, [{"type": "thinking", "thinking": "Private"}]),
                   row(5, text("Wrong session"), sessionId="unbound"),
                   row(6, text("Subagent reply"), isSidechain=True),
                   row(7, text("API status"), isApiErrorMessage=True),
                   row(8, "Internal wake", **prompt)]
        partial = json.dumps(row(9, text("Another answer")))
        native.write_text("\n".join(map(json.dumps, records)) + "\n" + partial)

        def snapshot():
            return self.request("snapshot", session=session, reflow="agents")["panes"][0].get("messages", [])

        self.assertEqual([message["text"] for message in snapshot()], ["Your question", "Real answer", "Real answer"])
        self.assertTrue(snapshot()[0]["operator"])
        day = datetime.now(timezone.utc).strftime("%Y/%m/%Y-%m-%d.ndjson")
        events = self.audit / "events" / day
        events.parent.mkdir(parents=True)
        events.write_text(json.dumps({"event_id": "audit-reply", "home": str(self.root), "project_id": "mercury-alpha",
                                      "launch_id": launch, "kind": "agent-message", "source": {"kind": "claude-jsonl"},
                                      "ts": reply["timestamp"], "content": {"inline": "Real answer"}}) + "\n")
        with native.open("a") as handle:
            handle.write("\n")
        self.assertEqual([message["text"] for message in snapshot()],
                         ["Your question", "Real answer", "Real answer", "Another answer"])
        self.assertAlmostEqual(snapshot()[1]["at"], now + 2, places=5)
        self.tmux("set-environment", "-t", "mercury-alpha", "MERCURY_AUDIT", "0")
        self.assertEqual([message["id"] for message in snapshot()], ["audit-reply"])
        self.tmux("set-environment", "-t", "mercury-alpha", "-u", "MERCURY_AUDIT")
        (self.audit / "DISABLED").touch()
        self.assertEqual(snapshot(), [])
        (self.audit / "DISABLED").unlink()
        enable_at = now + 2.5
        enable = json.dumps({"action": "enable", "boundary": "after-enable",
                             "ts": datetime.fromtimestamp(enable_at, timezone.utc).isoformat()})
        (self.audit / "switches.ndjson").write_text(enable + "\n")
        boundaries = self.audit / "enable-boundaries"
        boundaries.mkdir()
        boundary = boundaries / (hashlib.sha256(enable.encode()).hexdigest() + ".json")
        boundary.write_text("{}")
        os.utime(boundary, (enable_at, enable_at))
        self.assertEqual([message["text"] for message in snapshot()], ["Real answer", "Real answer", "Another answer"])
        self.assertEqual(snapshot()[0]["id"], "audit-reply")

    def test_claude_questions_and_skill_context_in_conversation(self):
        target = "mercury-alpha"
        session = next(s["id"] for s in self.request("sessions")["sessions"] if s["name"] == target)
        native = "12345678-1234-4123-8123-123456789abc"
        config = self.root / "claude-config"
        folder = config / "projects" / "alpha"
        folder.mkdir(parents=True)
        self.tmux("set-environment", "-t", target, "CLAUDE_CONFIG_DIR", str(config))
        launch = "l-test-2026"
        (self.collab / "state/conversations.tsv").write_text(
            f"{native}\tclaude-code\t{target}\t{self.collab}\t{launch}\t2026-12-01T00:00:00Z\n")
        log = folder / (native + ".jsonl")
        now = datetime.now(timezone.utc)
        stamp = now.isoformat()
        questions = {"questions": [
            {"question": "Where?", "options": [{"label": "Local", "description": "Hidden context"}]},
            {"question": "Continue?", "options": [{"label": "Yes"}, {"label": "No"}]},
        ]}
        ask = {"type": "tool_use", "id": "tool-1", "name": "AskUserQuestion", "input": questions}
        item = {"type": "assistant", "sessionId": native, "uuid": "ask", "timestamp": stamp,
                "message": {"content": [ask]}}
        log.write_text(json.dumps(item) + "\n")
        events = self.audit / "events" / now.strftime("%Y/%m/%Y-%m-%d.ndjson")
        events.parent.mkdir(parents=True)
        common = {"home": str(self.root), "project_id": target, "launch_id": launch, "ts": stamp,
                  "source": {"kind": "claude-jsonl"}, "kind": "tool-call"}
        audit = [
            {**common, "event_id": "call", "labels": {"tool": "AskUserQuestion"},
             "content": {"inline": json.dumps(questions)}},
            {**common, "event_id": "internal", "kind": "agent-input",
             "content": {"inline": json.dumps({"type": "text", "text": "Base directory for this skill: hidden"})}},
            {**common, "event_id": "other", "labels": {"tool": "Skill"}, "content": {"inline": "Hidden skill"}},
            {**common, "event_id": "broken", "labels": {"tool": "AskUserQuestion"}, "content": {"inline": "{"}},
        ]
        events.write_text("".join(json.dumps(event) + "\n" for event in audit))

        def messages():
            return self.request("snapshot", session=session, reflow="agents")["panes"][0]["messages"]

        question, = messages()
        self.assertEqual(question["id"], "claude-current-question")
        self.assertIn("switch to Terminal", question["text"])
        body = "Where?\n- Local\n\nContinue?\n- Yes\n- No"
        self.assertIn(body, question["text"])
        self.assertNotIn("Hidden context", question["text"])
        before = self.tmux("capture-pane", "-p", "-t", self.first)
        chat = {"text": "Unrelated request", "paste": True, "enter": True}
        with self.assertRaises(HTTPError) as blocked:
            self.request("input", session=session, pane=self.first, input=chat)
        self.assertEqual(blocked.exception.code, 409)
        self.assertIn(b"Terminal", blocked.exception.read())
        self.assertEqual(before, self.tmux("capture-pane", "-p", "-t", self.first))
        result = {**item, "type": "user", "uuid": "answer",
                  "message": {"content": [{"type": "tool_result", "tool_use_id": "tool-1", "content": "Hidden"}]},
                  "toolUseResult": {"answers": {"Where?": "My answer", "Continue?": "Yes", "Other": "Hidden"}}}
        skill = {**item, "type": "user", "uuid": "skill", "isMeta": True, "message": {"content": "Hidden skill"}}
        with log.open("a") as handle:
            handle.write(json.dumps(result) + "\n" + json.dumps(skill) + "\n")
        self.assertEqual([row["text"] for row in messages()], [body, "My answer"])
        self.request("input", session=session, pane=self.first, input=chat)
        self.assertIn(chat["text"], [row["text"] for row in messages()])
        log.write_text("")
        self.assertEqual([row["text"] for row in messages()], [body, chat["text"]])

    def test_claude_question_boundaries_and_prompt_matching(self):
        import io
        from transcript import Transcript, question_fields
        for invalid in (None, {}, {"questions": 1}, {"questions": [[], {"question": " "}]}):
            self.assertEqual(question_fields(invalid), {})
        stamp = datetime.now(timezone.utc)
        ask = {"type": "tool_use", "id": "ask", "name": "AskUserQuestion",
               "input": {"questions": [{"question": "Which?"}]}}
        row = {"type": "assistant", "sessionId": "bound", "uuid": "call", "timestamp": stamp.isoformat(),
               "message": {"content": [ask]}}
        answer = {"type": "tool_result", "tool_use_id": "ask", "content": "Private tool output"}
        later = datetime.fromtimestamp(stamp.timestamp() + 600, timezone.utc)
        result = {**row, "uuid": "answer", "type": "user", "timestamp": later.isoformat(),
                  "message": {"content": [answer]}, "toolUseResult": {"answers": {"Which?": "My answer"}}}

        def read(*records):
            data = io.BytesIO("".join(json.dumps(record) + "\n" for record in records).encode())
            return Transcript.claude_messages(data, "bound", 0, set())

        for key in ["isSidechain", "isMeta"]:
            self.assertEqual(read({**row, key: True}, result), [])
        for rejected in [{**answer, "is_error": True}, {**answer, "tool_use_id": "other"}]:
            actual = read(row, {**result, "message": {"content": [rejected]}})
            self.assertEqual([item["text"] for item in actual], ["Which?"])
        tr = Transcript(self.audit)
        tr.remember_prompt("s", "%1", "My answer", stamp.timestamp() + 1)
        merged = tr.with_sent_prompts(read(row, result), "s", "%1")
        self.assertEqual([item["text"] for item in merged], ["Which?", "My answer"])
        self.assertTrue(merged[1]["id"].startswith("remote-"))
        native = {"direction": "prompt", "at": 1, "text": "What’s next?"}
        echo = {**native, "text": native["text"].encode().decode("latin-1")}
        self.assertEqual(tr.with_native_messages([echo], [native]), [native])
        self.assertEqual(len(tr.with_native_messages([{**echo, "at": 2}], [native])), 2)

    def test_conversation_filters_progress_after_merging_sources(self):
        import io
        from codex_native import public_messages
        from transcript import Transcript
        tr = Transcript(self.audit)
        now = datetime.now(timezone.utc).isoformat()
        for role in ("claude-code", "codex"):
            rows = []
            for index, text in enumerate(["Checking files", "Which file?", "[[MERCURY:ALERT]] Review", "Done"]):
                if role == "claude-code":
                    message = {"content": [{"type": "text", "text": text}],
                               "stop_reason": "end_turn" if index == 3 else "tool_use"}
                    rows.append({"type": "assistant", "sessionId": "bound", "uuid": str(index),
                                 "message": message, "timestamp": now})
                else:
                    payload = {"type": "message", "role": "assistant", "id": str(index),
                               "phase": "final_answer" if index == 3 else "commentary",
                               "content": [{"type": "output_text", "text": text}]}
                    rows.append({"type": "response_item", "payload": payload, "timestamp": now})
            data = ("\n".join(map(json.dumps, rows)) + "\n").encode()
            if role == "claude-code":
                native = tr.claude_messages(io.BytesIO(data), "bound", 0, set())
            else:
                path = self.root / "codex.jsonl"
                path.write_bytes(data)
                native = public_messages(path)
            audit = [{"id": "audit", "direction": "reply", "text": "Checking files", "at": native[0]["at"]}]
            merged = tr.with_native_messages(audit, native)
            pane = {"role": role, "id": "%0"}
            self.assertEqual([m["text"] for m in tr.conversation_view(merged, pane, "session", 0)],
                             ["Which file?", "[[MERCURY:ALERT]] Review", "Done"])
            self.assertEqual(len(merged), 4)
            self.assertEqual(tr.conversation_view([], pane, "session", 0), [])

    def test_claude_visible_answer_requires_matching_turn(self):
        from transcript import Transcript
        tr = Transcript(self.audit)
        prompt = {"id": "p", "direction": "prompt", "operator": True, "at": 10,
                  "text": "Did the concurrent requests improve the result?"}
        screen = ("\x1b[38;5;231m\x1b[48;5;236m❯ Did the concurrent requests improve…\x1b[39m \n\n"
                  "\x1b[38;5;231m\x1b[49m● \x1b[39mYes, for the\n  larger runs.\x1b[38;5;248m expand\x1b[39m\n\n"
                  "\x1b[38;5;114m● Tool output\n")
        pane = {"id": "%0", "role": "claude-code", "height": 10, "screen": screen}
        for bad in ("", screen.replace("concurrent", "single"), screen.replace("231m\x1b[49m", "114m\x1b[49m"),
                    screen.split("larger")[0], screen.replace("❯", "›")):
            self.assertEqual(tr.conversation_view([prompt], dict(pane, screen=bad), "s", 1), [prompt])
        self.assertEqual(tr.conversation_view([prompt], pane, "s", None), [prompt])
        self.assertEqual(tr.conversation_view([prompt], dict(pane, height=3), "s", 1), [prompt])
        messages = tr.conversation_view([prompt], pane, "s", 1)
        self.assertEqual([m["text"] for m in messages], [prompt["text"], "Yes, for the larger runs."])
        pane["screen"] = ""
        self.assertEqual(tr.conversation_view([prompt], pane, "s", 1), messages)
        self.assertEqual(tr.conversation_view([prompt], pane, "other", 1), [prompt])
        self.assertEqual(tr.conversation_view([prompt], pane, "s", 2), [prompt])
        reply = {**messages[1], "id": "native", "at": 11, "text": "Yes, for the larger runs.\nMore details."}
        self.assertEqual(tr.conversation_view([prompt, reply], pane, "s", 1), [prompt, reply])
        repeated = dict(prompt, id="again", at=20)
        pane["screen"] = screen + screen.replace("Yes, for the", "Also for the")
        pane["height"] = 20
        both = tr.conversation_view([prompt, repeated], pane, "repeated", 1)
        self.assertEqual([row["text"] for row in both],
                         [prompt["text"], "Yes, for the larger runs.", prompt["text"], "Also for the larger runs."])

    def test_claude_wrapped_prompt_and_count_before_summary(self):
        from transcript import Transcript
        tr = Transcript(self.audit)
        prompt = {"id": "p", "direction": "prompt", "operator": True, "at": 10,
                  "text": "Please check our guidelines.  Include the speed limits\nand quality trade-offs in the report."}
        wrapped = ("\x1b[48;5;236m❯ \x1b[38;5;231mPlease check our guidelines. \x1b[39m  \n"
                   "  \x1b[38;5;231mInclude the speed limits\n  and quality trade-offs\n  in the report.\n\n")
        count = "\x1b[49m  \x1b[38;5;248mRan \x1b[1m5 \x1b[0m\x1b[38;5;248mshell commands\x1b[39m\n\n"
        summary = "\x1b[38;5;231m● \x1b[39mThe rule is already\n  in the report. \x1b[38;5;248m·\xa0summary\n\n"
        later = "\x1b[38;5;231m● \x1b[39mThe next test is running.\n\n"
        reply = {"id": "r", "direction": "reply", "at": 14, "text": "The next test is running."}
        pane = {"id": "%0", "role": "claude-code", "height": 42}
        def display(screen, rows, session):
            return [row["text"] for row in tr.conversation_view(rows, dict(pane, screen=screen), session, 1)]
        frame = wrapped + count + summary + count + later
        expected = [prompt["text"], "The rule is already in the report.", reply["text"]]
        for bad in (frame.replace("quality", "other"), frame.replace("commands", "commands with output"),
                    frame.replace("248mRan", "114mRan"), frame.replace("231m●", "114m●")):
            self.assertEqual(display(bad, [prompt], "bad"), [prompt["text"]])
        self.assertEqual(display(frame, [prompt, reply], "s"), expected)
        clipped = summary + count + later
        self.assertEqual(display(clipped, [prompt, reply], "clipped"), expected)
        self.assertEqual(display(clipped, [prompt], "missing"), [prompt["text"]])
        self.assertEqual(display(clipped, [prompt, reply, reply], "ambiguous"),
                         [prompt["text"], reply["text"], reply["text"]])
        self.assertEqual(display(clipped.replace("summary", "tool"), [prompt, reply], "unmarked"),
                         [prompt["text"], reply["text"]])
        tr.screen_answers([prompt], dict(pane, screen=frame), ("offline", "%0", 1))
        self.assertEqual(display("", [prompt, reply], "offline"), expected)

    def test_claude_main_text_before_tool_is_not_background(self):
        import io
        from transcript import Transcript
        row = {"type": "assistant", "uuid": "primary", "timestamp": "2026-12-30T11:00:00Z", "sessionId": "bound",
               "isSidechain": False, "message": {"stop_reason": "tool_use", "content": [
                   {"type": "text", "text": "The rule is already in the report."},
                   {"type": "tool_use", "name": "Bash", "input": {"command": "hidden"}}]}}
        records = [row, dict(row, isSidechain=True, uuid="worker"), dict(row, isMeta=True, uuid="meta")]
        data = io.BytesIO(("\n".join(map(json.dumps, records)) + "\n").encode())
        rows = Transcript.claude_messages(data, "bound", 0, set())
        pane = {"role": "claude-code", "id": "%1"}
        visible = Transcript(self.audit).conversation_view(rows, pane, "s", 0)
        self.assertEqual([r["text"] for r in visible], ["The rule is already in the report."])
        prompt = dict(row, type="user", uuid="p", origin={"kind": "human"}, promptSource="typed",
                      message={"content": "Is it included?"})
        del row["isSidechain"]
        data = io.BytesIO(("\n".join(map(json.dumps, [prompt, row])) + "\n").encode())
        rows = Transcript.claude_messages(data, "bound", 0, set())
        self.assertFalse(rows[1].get("progress"), "Keep ambiguous replies to a human prompt")

    def test_claude_mid_turn_prompts_and_pending_question(self):
        import io
        from transcript import Transcript
        now = datetime.now(timezone.utc).isoformat()
        row = {"type": "attachment", "uuid": "correction", "timestamp": now, "sessionId": "bound",
               "rendered": [{"content": "Internal system reminder: must not display"}],
               "attachment": {"type": "queued_command", "prompt": "Never rename the company repo",
                              "humanTurn": True, "commandMode": "prompt", "origin": {"kind": "human"}}}
        machine = {**row, "uuid": "machine", "attachment": {**row["attachment"], "origin": {"kind": "agent"}}}
        thinking = {"type": "assistant", "uuid": "private", "timestamp": now, "sessionId": "bound",
                    "message": {"content": [{"type": "thinking", "thinking": "Private content"}]}}
        reader = io.BytesIO(("\n".join(map(json.dumps, [row, machine, thinking])) + "\n").encode())
        messages = Transcript.claude_messages(reader, "bound", 0, set())
        self.assertEqual([m["text"] for m in messages], ["Never rename the company repo"])
        self.assertTrue(messages[0]["operator"])
        self.assertEqual(messages[0]["direction"], "prompt")
        transcript = Transcript(self.audit)
        transcript.remember_prompt("session", "%1", messages[0]["text"], messages[0]["at"])
        self.assertEqual(len(transcript.with_sent_prompts(messages, "session", "%1")), 1)
        screen = "Activity to hide\n Ask · Rename what\n │ What should be renamed?\n 1. [ ] Local folders\n ❯ Submit\n ↑/↓ to navigate · enter to confirm · esc to cancel\n"
        question = Transcript.claude_question(screen)
        self.assertIn("What should be renamed?", question["text"])
        self.assertIn("switch to Terminal", question["text"])
        self.assertNotIn("Activity to hide", question["text"])
        self.assertIsNone(question["at"])
        self.assertEqual(Transcript.claude_question(screen.replace("[ ]", "[✔]"))["id"], question["id"])
        self.assertIsNone(Transcript.claude_question("Ask · Old question without an active chooser"))
        self.assertIsNone(Transcript.claude_question("Question answered. Normal prompt now."))
        from relay import Mercury
        mercury = Mercury(str(self.root / "tmux"), {}, self.audit, self.root / "limits.json")
        session = next(s for s in mercury.inventory().values() if s["name"] == "mercury-alpha")
        original_tmux = mercury.tmux
        def capture(*args):
            if args == ("capture-pane", "-p", "-J", "-t", self.first):
                return screen
            return original_tmux(*args)
        with mock.patch.object(mercury, "tmux", side_effect=capture):
            pane = mercury.snapshot(session, False, None, "agents")["panes"][0]
            self.assertEqual(pane["messages"][-1]["id"], "claude-current-question")
        pane = mercury.snapshot(session, False, None, "agents")["panes"][0]
        self.assertNotIn("claude-current-question", [m["id"] for m in pane.get("messages", [])])

    def test_audit_usage_counts_provider_requests_not_message_blocks(self):
        sessions = {item["name"]: item["id"] for item in self.request("sessions")["sessions"]}
        now = datetime.now(timezone.utc)
        events = self.audit / "events" / now.strftime("%Y/%m/%Y-%m-%d.ndjson")
        events.parent.mkdir(parents=True)
        rows = []

        def capture(project, kind, records):
            data = ("\n".join(map(json.dumps, records)) + "\n").encode()
            digest = hashlib.sha256(data).hexdigest()
            directory = self.audit / "raw" / "sha256" / digest[:2]
            directory.mkdir(parents=True, exist_ok=True)
            with gzip.open(directory / (digest + ".gz"), "wb") as stream:
                stream.write(data)
            rows.append(json.dumps({"home": str(self.root), "project_id": project, "launch_id": "l-test-2026",
                                    "kind": "agent-message", "content": {"inline": "A reply"},
                                    "source": {"kind": kind, "digest": "sha256:" + digest}}))

        def claude(output):
            return {"type": "assistant", "timestamp": now.isoformat(), "message": {"id": "same-request", "usage": {
                "input_tokens": 40, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 20,
                "output_tokens": output}}}

        capture("mercury-alpha", "claude-jsonl", [claude(2), claude(8)])
        capture("mercury-beta", "claude-jsonl", [claude(99)])
        capture("mercury-alpha", "symi-rollout", [{"type": "assistant/message", "timestamp": now.isoformat(),
                "data": {"usage": {"uncachedInputTokens": 5, "outputTokens": 10, "cacheReadTokens": 25}}}])
        events.write_text("\n".join(rows) + "\n")
        alpha = self.request("snapshot", session=sessions["mercury-alpha"], reflow="agents")["panes"]
        self.assertEqual(alpha[0]["usage"], {"total": 168, "cached": 100, "perMinute": 168,
                                             "cachedPerMinute": 100, "source": "Audit"})
        self.assertEqual(alpha[0]["usageMeters"]["total"], {"level": "green", "value": 168, "max": 50_000_000})
        self.assertEqual(alpha[1]["usage"], {"total": 40, "cached": 25, "perMinute": 40,
                                             "cachedPerMinute": 25, "source": "Audit"})
        beta = self.request("snapshot", session=sessions["mercury-beta"], reflow="agents")["panes"]
        self.assertEqual(beta[0]["usage"]["total"], 259)
        self.assertNotIn("usage", beta[1])

    def test_restarted_claude_follows_only_the_live_pane_in_this_launch(self):
        session = next(s["id"] for s in self.request("sessions")["sessions"] if s["name"] == "mercury-alpha")
        config = self.root / "claude-config"
        directory = config / "projects" / "project"
        directory.mkdir(parents=True)
        (config / "sessions").mkdir()
        old = "12345678-1234-4123-8123-123456789abc"
        new = "12345678-1234-4123-8123-123456789def"
        (self.collab / "state/conversations.tsv").write_text(
            f"{old}\tclaude-code\tmercury-alpha\t{self.collab}\tl-test-2026\t2026-12-01T00:00:00Z\n")
        self.tmux("set-environment", "-t", "mercury-alpha", "CLAUDE_CONFIG_DIR", str(config))
        executable = self.root / "claude"
        executable.symlink_to(shutil.which("cat"))
        self.tmux("respawn-pane", "-k", "-t", self.first, f"{shlex.quote(str(executable))}; exit")
        root, tmux_id = self.tmux("display-message", "-p", "-t", self.first,
                                  "#{pane_pid} #{session_name}:#{window_id}.#{pane_id}").split()
        for _ in range(50):
            children = Path(f"/proc/{root}/task/{root}/children").read_text().split()
            if children:
                break
            time.sleep(.02)
        pid = int(children[0])
        binding = dict(pid=pid, procStart=process_record(pid)["start"], sessionId=new,
                       kind="interactive", tmux=tmux_id)
        path = config / "sessions" / f"{pid}.json"
        for native_id, text in ((old, "Before restart"), (new, "After restart")):
            row = dict(uuid=native_id, type="assistant", timestamp=datetime.now(timezone.utc).isoformat(),
                       sessionId=native_id, message=dict(id=native_id, usage={"output_tokens": 10},
                                                       content=[dict(type="text", text=text)]))
            (directory / (native_id + ".jsonl")).write_text(json.dumps(row) + "\n")

        def check(expected, **change):
            path.write_text(json.dumps({**binding, **change}))
            pane = self.request("snapshot", session=session, reflow="agents")["panes"][0]
            self.assertEqual([m["text"] for m in pane["messages"]], expected)
            self.assertEqual(pane["usage"]["total"], len(expected) * 10)

        check(["Before restart", "After restart"])
        check(["Before restart"], procStart="0")
        check(["Before restart"], tmux=tmux_id + "9")
        check(["Before restart"], kind="background")
        self.tmux("set-environment", "-t", "mercury-alpha", "MERCURY_AUDIT", "0")
        path.write_text(json.dumps(binding))
        pane = self.request("snapshot", session=session, reflow="agents")["panes"][0]
        self.assertNotIn("messages", pane)
        self.assertNotIn("usage", pane)

    def test_claude_live_meter_and_watchdog_without_current_audit(self):
        sessions = {item["name"]: item["id"] for item in self.request("sessions")["sessions"]}
        session = sessions["mercury-alpha"]
        config = self.root / "claude-config"
        native_id = "12345678-1234-4123-8123-123456789abc"
        native = config / "projects" / "old-project-path" / (native_id + ".jsonl")
        native.parent.mkdir(parents=True)
        self.tmux("set-environment", "-t", "mercury-alpha", "CLAUDE_CONFIG_DIR", str(config))
        ledger = self.collab / "state/conversations.tsv"
        binding = f"{native_id}\tclaude-code\tmercury-alpha\t{self.collab}\tl-test-2026\t2026-12-01T00:00:00Z\n"
        ledger.write_text(binding)
        now = datetime.now(timezone.utc)

        def row(key, output, **extra):
            return json.dumps({"type": "assistant", "timestamp": now.isoformat(), "sessionId": native_id,
                               "message": {"id": key, "usage": {"output_tokens": output,
                                           "input_tokens": 10, "cache_read_input_tokens": 100}}, **extra})

        def pane():
            return self.request("snapshot", session=session, reflow="agents")["panes"][0]

        native.write_text("\n".join([row("one", 1), row("one", 8), row("other", 300, sessionId="other"),
                                      row("child", 100, isSidechain=True), row("old", 900, timestamp="2000-01-01T00:00:00Z"),
                                      row("two", 2)]))
        self.assertEqual(pane()["usageMeters"]["rate"]["value"], 18)
        self.assertNotIn("usage", self.request("snapshot", session=sessions["mercury-beta"], reflow="agents")["panes"][0])
        with native.open("a") as handle:
            handle.write("\n")
        self.assertEqual(pane()["usage"]["total"], 230)
        # Delayed audit includes one older version of a live request and one audit-only request.
        data = (row("one", 3) + "\n" + row("three", 5) + "\n").encode()
        digest = hashlib.sha256(data).hexdigest()
        raw = self.audit / "raw" / "sha256" / digest[:2] / (digest + ".gz")
        raw.parent.mkdir(parents=True)
        raw.write_bytes(gzip.compress(data))
        events = self.audit / "events" / now.strftime("%Y/%m/%Y-%m-%d.ndjson")
        events.parent.mkdir(parents=True)
        events.write_text(json.dumps({"home": str(self.root), "project_id": "mercury-alpha",
                                      "launch_id": "l-test-2026", "kind": "agent-message",
                                      "source": {"kind": "claude-jsonl", "digest": "sha256:" + digest}}) + "\n")
        self.assertEqual(pane()["usage"]["total"], 345)
        self.assertEqual(pane()["usageMeters"]["rate"]["value"], 45)
        self.tmux("set-environment", "-t", "mercury-alpha", "MERCURY_AUDIT", "0")
        self.assertEqual(pane()["usage"]["total"], 228)
        self.tmux("set-environment", "-t", "mercury-alpha", "-u", "MERCURY_AUDIT")
        ledger.write_text(binding.replace("l-test-2026", "previous"))
        self.assertEqual(pane()["usage"]["total"], 228)
        ledger.write_text(binding)
        self.tmux("respawn-pane", "-k", "-t", self.first, shlex.join(["bash", "-c", "cat; exec bash"]))
        self.addCleanup(ProcessGuard(self.tmux).resume, self.first)
        with native.open("a") as handle:
            handle.write(row("burst", 800_000) + "\n")
        # The background watcher must enforce live readings without a connected app.
        deadline = time.monotonic() + 9
        while time.monotonic() < deadline:
            if ProcessGuard(self.tmux).saved(self.first):
                break
            time.sleep(.1)
        self.assertTrue(ProcessGuard(self.tmux).saved(self.first))
        self.assertEqual(pane()["cutoffReason"], "rate")
        with self.assertRaises(HTTPError) as blocked:
            self.request("cutoff", session=session, pane=self.first, input={"action": "resume"})
        self.assertEqual(blocked.exception.code, 409)

    def test_codex_rate_uses_reported_cumulative_deltas(self):
        rollout = self.root / "rollout-fixture.jsonl"
        now = time.time()
        rows = [{"type": "event_msg", "timestamp": datetime.fromtimestamp(now - age, timezone.utc).isoformat(),
                 "payload": {"type": "token_count", "info": {"total_token_usage": {
                     "total_tokens": total, "cached_input_tokens": cached}}}}
                for age, total, cached in [(70, 1000, 750), (20, 3200, 2600), (5, 3200, 2600)]]
        rollout.write_text("\n".join(map(json.dumps, rows)) + "\n")
        self.assertEqual(Usage.codex_usage(rollout, now),
                         {"total": 3200, "cached": 2600, "perMinute": 2200, "source": "Codex rollout"})

    def test_six_hour_usage_expires_and_survives_reader_restart(self):
        from usage import CodexUsageReader, TOTAL_WINDOW
        now = int(time.time())
        rollout = self.root / "rollout-window.jsonl"
        def event(at, total, cached):
            return {"type": "event_msg", "timestamp": datetime.fromtimestamp(at, timezone.utc).isoformat(),
                    "payload": {"type": "token_count", "info": {"total_token_usage": {
                        "total_tokens": total, "cached_input_tokens": cached}}}}
        rows = [event(now - TOTAL_WINDOW - 10, 10_000, 8000),
                event(now - TOTAL_WINDOW, 12_000, 9000), event(now - 70, 12_100, 9050),
                event(now - 20, 12_300, 9150), event(now - 10, 12_300, 9150)]
        rollout.write_text("\n".join(map(json.dumps, rows)) + "\n")
        reader = CodexUsageReader()
        expected = {"total": 300, "cached": 150, "perMinute": 200, "source": "Codex rollout"}
        self.assertEqual(reader.read(rollout, now), expected)
        self.assertEqual(CodexUsageReader().read(rollout, now), expected)
        self.assertEqual(reader.read(rollout, now + TOTAL_WINDOW)["total"], 0)
        with rollout.open("a") as handle:
            handle.write(json.dumps(event(now + TOTAL_WINDOW + 1, 12_350, 9160)))
        self.assertEqual(reader.read(rollout, now + TOTAL_WINDOW + 2)["total"], 0)
        with rollout.open("a") as handle:
            handle.write("\n")
        self.assertEqual(reader.read(rollout, now + TOTAL_WINDOW + 2)["total"], 50)
        # Replacement/truncation invalidates incremental offsets and baselines.
        rollout.write_text(json.dumps(event(now + TOTAL_WINDOW + 3, 25, 5)) + "\n")
        self.assertEqual(reader.read(rollout, now + TOTAL_WINDOW + 4)["total"], 25)
        # Audit request timestamps use the same exclusive lower boundary.
        usage = Usage(self.audit)
        samples = [("old", now - TOTAL_WINDOW, 10000, 8000), ("new", now - 20, 200, 100)]
        for role in ("claude-code", "symi"):
            with mock.patch.object(usage, "capture", return_value=samples), mock.patch("usage.time.time", return_value=now):
                result = usage.audited(role, ["fixture"], "launch", 0)
                self.assertEqual((result["total"], result["cached"], result["perMinute"]), (200, 100, 200))
            with mock.patch("usage.time.time", return_value=now + TOTAL_WINDOW):
                self.assertEqual(usage.audited(role, ["fixture"], "launch", 0)["total"], 0)
        cutoff = Cutoff(self.root / "limits-window.json")
        self.assertEqual(cutoff.meters("codex", {"total": 300}, budget_start=10000)["total"]["value"], 300)

    def test_codex_rollout_includes_the_pane_process(self):
        rollout = self.root / ".codex/sessions/rollout-direct.jsonl"
        rollout.parent.mkdir(parents=True)
        rollout.write_text("")
        holder = ("import ctypes,sys,time; ctypes.CDLL(None).prctl(15,b'codex',0,0,0); "
                  "f=open(sys.argv[1]); print('ready',flush=True); time.sleep(30)")
        process = subprocess.Popen([sys.executable, "-c", holder, str(rollout)],
                                   stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop_relay, process)
        self.assertEqual(process.stdout.readline().strip(), "ready")
        with mock.patch("usage.Path.home", return_value=self.root):
            self.assertEqual(Usage.codex_rollout(str(process.pid)), rollout)

    def test_codex_readers_release_connections_before_gc(self):
        from codex_native import resolve_index, shared_server_client
        home = self.root / ".codex"
        home.mkdir()
        files = [home / "state_5.sqlite", home / "logs_2.sqlite"]
        for path in files:
            with closing(sqlite3.connect(path)) as db:
                db.execute("PRAGMA journal_mode=WAL")

        # Keep references to real readers so garbage collection cannot hide a leak.
        connect = sqlite3.connect
        readers = []

        def open_reader(*args, **kwargs):
            reader = connect(*args, **kwargs)
            readers.append(reader)
            self.addCleanup(reader.close)
            return reader

        with mock.patch("codex_native.Path.home", return_value=self.root):
            for ready in (False, True):
                if ready:
                    with closing(connect(files[0])) as db:
                        db.execute("CREATE TABLE threads(cwd TEXT, archived INTEGER)")
                    with closing(connect(files[1])) as db:
                        db.execute("CREATE TABLE logs(thread_id TEXT, process_uuid TEXT, ts INTEGER, "
                                   "target TEXT, feedback_log_body TEXT)")
                with mock.patch("codex_native.sqlite3.connect", side_effect=open_reader):
                    self.assertIsNone(resolve_index(home, self.root, "visible"))
                    self.assertFalse(shared_server_client(os.getpid()))
                self.assertEqual(len(readers), 2)
                for reader in readers:
                    with self.assertRaises(sqlite3.ProgrammingError):
                        reader.execute("SELECT 1")
                readers.clear()

    def test_tmux_launch_errors_identify_relay_exhaustion(self):
        mercury = relay.Mercury(None, [], self.audit, self.root / "cutoff")
        cases = [(OSError(errno.EMFILE, "limit"), "open files"),
                 (OSError(errno.ENFILE, "limit"), "open files"),
                 (FileNotFoundError(), "unavailable"),
                 (subprocess.TimeoutExpired("tmux", 3), "timed out")]
        for error, expected in cases:
            with self.subTest(error=error), mock.patch("relay.subprocess.run", side_effect=error):
                with self.assertRaisesRegex(relay.RelayError, expected) as caught:
                    mercury.tmux("list-sessions")
                self.assertEqual(caught.exception.status, 503)

    def test_codex_shared_server_binding_and_public_replies(self):
        from codex_native import normalized, public_messages, resolve_index
        home = self.root / ".codex"
        (home / "sessions").mkdir(parents=True)
        now = time.time()
        reply = "The GraphOptimization reviewer is ready. The focused tests passed, and the full suite comparison is pending."
        def write_rollout(native_id, message, total):
            path = home / "sessions" / ("rollout-" + native_id + ".jsonl")
            rows = [{"type": "session_meta", "payload": {"id": native_id, "cwd": str(self.root)}},
                    {"type": "response_item", "timestamp": datetime.fromtimestamp(now - 80, timezone.utc).isoformat(),
                     "payload": {"type": "message", "id": native_id + "-reply", "role": "assistant",
                                 "phase": "final_answer", "content": [{"type": "output_text", "text": message}]}},
                    {"type": "event_msg", "timestamp": datetime.fromtimestamp(now - 75, timezone.utc).isoformat(),
                     "payload": {"type": "token_count", "info": {"total_token_usage": {"total_tokens": total}}}}]
            for role, phase, kind in [("assistant", "analysis", "message"), ("developer", None, "message"),
                                      ("assistant", None, "function_call"), ("tool", None, "message")]:
                rows.append({"type": "response_item", "timestamp": datetime.fromtimestamp(now, timezone.utc).isoformat(),
                             "payload": {"type": kind, "role": role, "phase": phase,
                                         "content": [{"type": "output_text", "text": "Must not be shown"}]}})
            path.write_text("\n".join(map(json.dumps, rows)) + "\n")
            return path
        one = write_rollout("one", reply, 1200)
        two = write_rollout("two", "Another independent session has a completely different response that is not visible in this terminal pane.", 9900)
        with closing(sqlite3.connect(home / "state_5.sqlite")) as db, db:
            db.execute("CREATE TABLE threads(id TEXT, rollout_path TEXT, cwd TEXT, archived INTEGER)")
            db.executemany("INSERT INTO threads VALUES(?,?,?,0)", [("one", str(one), str(self.root)), ("two", str(two), str(self.root))])
        screen = "• " + reply.replace(" ", "\n ") + "\n› Enter a command"
        self.assertEqual(resolve_index(home, self.root, screen), one)
        old_name = self.root / "old-project-name"
        old_name.symlink_to(self.root, target_is_directory=True)
        with closing(sqlite3.connect(home / "state_5.sqlite")) as db, db:
            db.execute("UPDATE threads SET cwd=? WHERE id='one'", (str(old_name),))
        rows = one.read_text().splitlines()
        metadata = json.loads(rows[0])
        metadata["payload"]["cwd"] = str(old_name)
        rows[0] = json.dumps(metadata)
        one.write_text("\n".join(rows) + "\n")
        self.assertEqual(resolve_index(home, self.root, screen), one)
        self.assertIsNone(resolve_index(home, self.root, "A generic empty terminal"))
        self.assertIsNone(resolve_index(home, self.collab, screen))
        messages = public_messages(one, now - 90)
        self.assertEqual([message["text"] for message in messages], [reply])
        self.assertEqual(public_messages(one, now - 70), [])
        holder = "import ctypes,time; ctypes.CDLL(None).prctl(15,b'codex',0,0,0); print('ready',flush=True); time.sleep(30)"
        process = subprocess.Popen([sys.executable, "-c", holder], cwd=self.root, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop_relay, process)
        self.assertEqual(process.stdout.readline().strip(), "ready")
        with mock.patch("usage.Path.home", return_value=self.root):
            self.assertEqual(Usage.codex_rollout(str(process.pid), screen), one)
            reading = Usage(self.audit).codex(one)
            self.assertEqual((reading["total"], reading["perMinute"]), (1200, 0))
        # Forked/copied history must not silently select either thread.
        write_rollout("two", reply, 9900)
        self.assertIsNone(resolve_index(home, self.root, screen))
        # Tool output and Markdown link rendering interrupt an otherwise unique reply.
        section = " ".join(f"Entry {index} verified." for index in range(22))
        long_reply = f"[Report](results.md)\n{section}\n[Details](details.md)"
        write_rollout("one", long_reply, 1200)
        clipped = "Report\n" + section[34:-28].replace(" ", "\n ") + "\nDetails"
        self.assertEqual(resolve_index(home, self.root, clipped), one)
        self.assertIsNone(resolve_index(home, self.root, section[:120]))
        self.assertIsNone(resolve_index(home, self.root, ""))
        write_rollout("two", "Independent introduction\n" + section + "\nOther conclusion", 9900)
        self.assertIsNone(resolve_index(home, self.root, clipped))
        # A wrapped Markdown list can break every sampled span of a long reply.
        introduction = "The workspace is ready for you to choose the next task."
        items = ["Review the changes from the latest revision.",
                 "Check the distribution with the local test suite.",
                 "Compare the two reports and save the findings."]
        listed = introduction + "\n\n" + "\n".join("- " + item for item in items)
        rendered = "• " + introduction + "\n" + "\n".join("  • " + item for item in items)
        rendered = rendered.replace("the latest", "the\n    latest")
        write_rollout("one", listed, 1200)
        self.assertEqual(resolve_index(home, self.root, rendered), one)
        self.assertIsNone(resolve_index(home, self.root, rendered.replace("distribution", "repository")))
        for marker in "-+*":
            self.assertEqual(normalized("\t" + marker + " item"), normalized("  • item"))
        for literal in ["--flag", "-3", "left - right"]:
            self.assertNotIn("•", normalized(literal))
        write_rollout("two", listed.replace("- ", "• "), 9900)
        self.assertIsNone(resolve_index(home, self.root, rendered))
        write_rollout("one", reply, 1200)
        self.assertEqual(resolve_index(home, self.root, screen), one)
        # A database path outside Codex's sessions is not an admissible source.
        with closing(sqlite3.connect(home / "state_5.sqlite")) as db, db:
            db.execute("UPDATE threads SET rollout_path=?", (str(self.root / "outside.jsonl"),))
        self.assertIsNone(resolve_index(home, self.root, screen))

    def test_shared_codex_client_is_not_reported_as_suspended(self):
        from codex_native import shared_server_client
        holder = "import ctypes,time; ctypes.CDLL(None).prctl(15,b'codex',0,0,0); print('ready',flush=True); time.sleep(30)"
        process = subprocess.Popen([sys.executable, "-c", holder], stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop_relay, process)
        self.assertEqual(process.stdout.readline().strip(), "ready")
        home = self.root / ".codex"
        home.mkdir()
        with closing(sqlite3.connect(home / "logs_2.sqlite")) as db, db:
            db.execute("CREATE TABLE logs(thread_id TEXT,process_uuid TEXT,ts INTEGER,target TEXT,feedback_log_body TEXT)")
            row = (None, f"pid:{process.pid}:test", int(time.time()), "codex_tui::app::startup",
                   "connected app-server platform has_platform_family=true")
            db.execute("INSERT INTO logs VALUES(?,?,?,?,?)", row)
        with mock.patch("codex_native.Path.home", return_value=self.root):
            self.assertTrue(shared_server_client(process.pid))
            self.assertFalse(shared_server_client(os.getpid()))
            tree = [dict(pid=999999, command="bash"), dict(pid=process.pid, command="codex")]
            guard = ProcessGuard(lambda *args: "")
            with mock.patch("process_guard.process_tree", return_value=tree):
                with self.assertRaisesRegex(OSError, "shared server"):
                    guard.pause("%1", 999999)
            # A stale PID's old logs cannot mark a new process as a shared client.
            with closing(sqlite3.connect(home / "logs_2.sqlite")) as db, db:
                db.execute("UPDATE logs SET ts=0")
            self.assertFalse(shared_server_client(process.pid))

    def test_symi_native_time_and_overlapping_captures_count_once(self):
        now = int(time.time() * 1000)
        first = {"type": "assistant/message", "seq": 5, "time": now,
                 "data": {"usage": {"uncachedInputTokens": 10, "outputTokens": 20,
                                    "cacheReadTokens": 30, "cacheWriteTokens": 40}}}
        second = {**first, "seq": 8, "time": now + 1}
        digests = []
        for rows in ([first], [first, second]):
            data = ("\n".join(map(json.dumps, rows)) + "\n").encode()
            # The native Symi log consists of concatenated Zstandard frames.
            compressed = subprocess.run(["zstd", "-cq"], input=data, capture_output=True, check=True).stdout
            digest = hashlib.sha256(compressed).hexdigest()
            path = self.audit / "raw/sha256" / digest[:2] / (digest + ".gz")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(gzip.compress(compressed))
            digests.append(digest)
        usage = Usage(self.audit)
        with mock.patch("usage.time.time", return_value=now / 1000 + 1):
            first_read = usage.audited("symi", digests[:1], "launch", now // 1000)
            self.assertIsNotNone(first_read)
            self.assertEqual(first_read["total"], 100)
            combined = usage.audited("symi", digests, "launch", now // 1000)
            self.assertEqual(combined, {"total": 200, "cached": 60, "perMinute": 200,
                                        "cachedPerMinute": 60, "source": "Audit"})

    def test_host_cutoff_runs_without_app_requests_and_latches_until_resume(self):
        sessions = {item["name"]: item["id"] for item in self.request("sessions")["sessions"]}
        session = sessions["mercury-alpha"]
        capture = self.root / "agent-keys"
        receiver = ("import os,sys,tty; tty.setraw(0); f=open(sys.argv[1], 'wb', buffering=0)\n"
                    "while True: f.write(os.read(0, 1024))")
        command = shlex.join([sys.executable, "-c", receiver, str(capture)])
        self.tmux("respawn-pane", "-k", "-t", self.first,
                  shlex.join(["bash", "-c", command + "; exec bash"]))
        self.addCleanup(ProcessGuard(self.tmux).resume, self.first)

        def wait_for(check):
            deadline = time.monotonic() + 9
            while time.monotonic() < deadline:
                if check():
                    return
                time.sleep(0.05)
            self.fail("Timed out waiting for the host cutoff")

        def state():
            return self.tmux("display-message", "-p", "-t", self.first,
                             "#{pane_input_off}:#{@mercury-usage-cutoff}")

        def cutoff(action, **limits):
            if action == "save":
                limits = {"warnTotal": 400_000, "warnRate": 500_000, **limits}
            return self.request("cutoff", session=session, pane=self.first, input={"action": action, **limits})

        wait_for(capture.exists)
        now = datetime.now(timezone.utc)
        events = self.audit / "events" / now.strftime("%Y/%m/%Y-%m-%d.ndjson")
        events.parent.mkdir(parents=True)

        def record_usage(request):
            usage = {"input_tokens": 799_800, "output_tokens": 200}
            message = {"type": "assistant", "timestamp": datetime.now(timezone.utc).isoformat(),
                       "message": {"id": request, "usage": usage}}
            data = (json.dumps(message) + "\n").encode()
            digest = hashlib.sha256(data).hexdigest()
            raw = self.audit / "raw" / "sha256" / digest[:2] / (digest + ".gz")
            raw.parent.mkdir(parents=True, exist_ok=True)
            raw.write_bytes(gzip.compress(data))
            event = {"home": str(self.root), "project_id": "mercury-alpha", "launch_id": "l-test-2026",
                     "kind": "agent-message", "source": {"kind": "claude-jsonl", "digest": "sha256:" + digest}}
            with events.open("a") as stream:
                stream.write(json.dumps(event) + "\n")

        def pane():
            return next(pane for pane in self.request("snapshot", session=session, reflow="agents")["panes"]
                        if pane["id"] == self.first)

        record_usage("busy")

        # Nothing goes through HTTP while the independent host watcher discovers the usage burst.
        wait_for(lambda: state() == "1:rate")
        wait_for(lambda: capture.read_bytes() == b"\x1b")
        self.assertEqual(self.tmux("display-message", "-p", "-t", self.second, "#{pane_input_off}"), "0")
        self.tmux("send-keys", "-t", self.first, "-l", "blocked wake")
        self.tmux("set-buffer", "blocked paste")
        self.tmux("paste-buffer", "-d", "-t", self.first)
        with self.assertRaises(HTTPError) as blocked:
            self.request("input", session=session, pane=self.first, input={"text": "blocked app", "enter": True})
        self.assertEqual(blocked.exception.code, 409)
        self.assertEqual(capture.read_bytes(), b"\x1b")
        with self.assertRaises(HTTPError) as still_hot:
            cutoff("resume")
        self.assertEqual(still_hot.exception.code, 409)
        self.assertIn("60-second token rate", json.load(still_hot.exception)["error"])
        with self.assertRaises(HTTPError) as invalid:
            cutoff("save", total=0, rate=1_000_000)
        self.assertEqual(invalid.exception.code, 400)

        cutoff("save", total=1_000_000, rate=1_000_000)
        self.assertEqual(state(), "1:rate")
        self.assertEqual(json.loads((self.root / "cutoff-limits.json").read_text())["claude-code"],
                         {"total": 1_000_000, "rate": 1_000_000, "warnTotal": 400_000, "warnRate": 500_000,
                          "rateBasis": "withoutCacheReads"})
        meters = Cutoff(self.root / "cutoff-limits.json").meters("claude-code", {"total": 910_000, "perMinute": 800_000})
        self.assertEqual((meters["total"]["level"], meters["rate"]["level"]), ("red", "yellow"))
        self.assertEqual(Cutoff(self.root / "cutoff-limits.json").limits("codex")["rate"], 750_000)
        cutoff("resume")
        self.assertEqual(state(), "0:")
        self.tmux("send-keys", "-t", self.first, "-l", "resumed")
        wait_for(lambda: capture.read_bytes() == b"\x1bresumed")
        cutoff("save", total=800_000, rate=700_000)
        self.assertEqual(state(), "1:total")
        self.assertFalse(pane()["cutoffWillRenew"])
        with self.assertRaises(HTTPError) as rate_also_reached:
            cutoff("resume")
        self.assertEqual(rate_also_reached.exception.code, 409)
        self.assertIn("60-second token rate", json.load(rate_also_reached.exception)["error"])
        cutoff("save", total=800_000, rate=1_000_000)
        with self.assertRaises(HTTPError) as still_over_window:
            cutoff("resume")
        self.assertIn("six-hour token total", json.load(still_over_window.exception)["error"])
        cutoff("save", total=1_500_000, rate=1_000_000)
        cutoff("resume")
        reopened = pane()
        self.assertEqual(state(), "0:")
        self.assertEqual(reopened["cutoffBudgetStart"], 0)
        self.assertEqual(reopened["usage"]["total"], 800_000)
        self.assertEqual(reopened["usageMeters"]["total"]["value"], 800_000)
        self.assertEqual(reopened["usageMeters"]["rate"]["value"], 800_000)
        self.assertEqual(reopened["cutoffLimits"]["total"], 1_500_000)
        cutoff("freeze")
        frozen = pane()
        self.assertEqual((frozen["status"], frozen["cutoffReason"], state()), ("Frozen", "manual", "1:manual"))
        cutoff("resume")
        self.assertEqual(pane()["cutoffBudgetStart"], 0)
        record_usage("next-request")
        wait_for(lambda: state() == "1:total")
        self.assertEqual(pane()["usage"]["total"], 1_600_000)

    def test_default_claude_cutoff_allows_cached_startup_and_still_limits_both_rates(self):
        path = self.root / "saved-cutoff.json"
        cutoff = Cutoff(path)
        startup = {"total": 1_109_676, "perMinute": 1_109_676, "cachedPerMinute": 1_035_870}
        self.assertIsNone(cutoff.exceeded("claude-code", startup))
        self.assertEqual(cutoff.meters("claude-code", startup)["rate"]["value"], 73_806)
        self.assertEqual(cutoff.exceeded("claude-code", {**startup, "cachedPerMinute": 0}), "rate")
        self.assertEqual(cutoff.exceeded("claude-code", {
            "total": 3_000_000, "perMinute": 3_000_000, "cachedPerMinute": 2_990_000,
        }), "raw-rate")
        for role in ("claude-code", "codex"):
            self.assertIsNone(cutoff.exceeded(role, {"total": 49_999_999}))
            self.assertEqual(cutoff.exceeded(role, {"total": 50_000_000}), "total")
        self.assertEqual(cutoff.exceeded("symi", {"total": 10_000_000}), "total")
        legacy = {"total": 10_000_000, "rate": 750_000, "warnTotal": 5_000_000, "warnRate": 500_000}
        path.write_text(json.dumps({"claude-code": legacy}))
        saved = Cutoff(path)
        self.assertEqual(saved.exceeded("claude-code", {"total": 10_000_000}), "total")
        self.assertEqual(saved.exceeded("claude-code", startup), "rate")
        saved.save("claude-code", legacy)
        self.assertEqual(saved.limits("claude-code"), legacy)

    def test_freeze_suspends_unresponsive_processes_and_survives_relay_restart(self):
        session = next(item["id"] for item in self.request("sessions")["sessions"]
                       if item["name"] == "mercury-alpha")
        parent_count, child_count = self.root / "parent-ticks", self.root / "child-ticks"
        worker = ("import os,sys,time\n"
                  "path=sys.argv[1] if os.fork() else sys.argv[2]\n"
                  "with open(path,'a',buffering=1) as f:\n"
                  " while True: f.write('tick\\n'); time.sleep(.01)\n")
        command = shlex.join([sys.executable, "-c", worker, str(parent_count), str(child_count)])
        self.tmux("respawn-pane", "-k", "-t", self.first,
                  shlex.join(["bash", "-c", command + "; exec bash"]))
        self.addCleanup(ProcessGuard(self.tmux).resume, self.first)
        for _ in range(100):
            if all(path.exists() and path.stat().st_size >= 15 for path in (parent_count, child_count)):
                break
            time.sleep(.01)
        else:
            self.fail("The synthetic agent and child did not start")
        self.request("cutoff", session=session, pane=self.first, input={"action": "freeze"})
        # This worker ignores terminal Escape. Its work must still stop.
        time.sleep(.05)
        sizes = [path.stat().st_size for path in (parent_count, child_count)]
        time.sleep(.15)
        self.assertEqual(sizes, [path.stat().st_size for path in (parent_count, child_count)])
        saved = ProcessGuard(self.tmux).saved(self.first)
        self.assertGreaterEqual(len(saved), 2)
        for pid in saved:
            self.assertEqual(process_record(pid)["state"], "T")

        self.stop_relay(self.relay_process)
        restarted = subprocess.Popen(self.relay_process.args, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop_relay, restarted)
        self.port = int(re.search(r":(\d+)\s*$", restarted.stdout.readline())[1])
        # A process identity mismatch must not signal a reused PID.
        pid, start = next(iter(saved.items()))
        signal_process(int(pid), str(int(start) + 1), signal.SIGCONT)
        self.assertEqual(process_record(pid)["state"], "T")
        self.request("cutoff", session=session, pane=self.first, input={"action": "resume"})
        for _ in range(100):
            if all(path.stat().st_size > size for path, size in zip((parent_count, child_count), sizes)):
                break
            time.sleep(.01)
        else:
            self.fail("Resume did not release both saved processes")
        self.assertEqual(ProcessGuard(self.tmux).saved(self.first), {})

    def test_freeze_reports_when_the_pane_cannot_be_suspended(self):
        session = next(item["id"] for item in self.request("sessions")["sessions"]
                       if item["name"] == "mercury-alpha")
        self.tmux("respawn-pane", "-k", "-t", self.first, "exec sleep 30")
        with self.assertRaises(HTTPError) as refused:
            self.request("cutoff", session=session, pane=self.first, input={"action": "freeze"})
        self.assertEqual(refused.exception.code, 503)
        snapshot = self.request("snapshot", session=session)["panes"][0]
        self.assertEqual(snapshot["status"], "Input locked")
        self.assertTrue(snapshot["cutoffPauseError"])
        self.assertTrue(snapshot["inputOff"])
        self.request("cutoff", session=session, pane=self.first, input={"action": "resume"})
        self.assertFalse(self.request("snapshot", session=session)["panes"][0]["inputOff"])

    def test_cutoff_failure_does_not_skip_other_panes(self):
        session = next(item["id"] for item in self.request("sessions")["sessions"]
                       if item["name"] == "mercury-alpha")
        now = datetime.now(timezone.utc)
        events = self.audit / "events" / now.strftime("%Y/%m/%Y-%m-%d.ndjson")
        events.parent.mkdir(parents=True)
        records = [
            ("claude-jsonl", {"type": "assistant", "timestamp": now.isoformat(),
                              "message": {"id": "call", "usage": {"input_tokens": 800_000}}}),
            ("symi-rollout", {"type": "assistant/message", "time": int(now.timestamp() * 1000), "seq": 1,
                              "data": {"usage": {"uncachedInputTokens": 800_000}}}),
        ]
        for kind, record in records:
            data = (json.dumps(record) + "\n").encode()
            digest = hashlib.sha256(data).hexdigest()
            path = self.audit / "raw/sha256" / digest[:2] / (digest + ".gz")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(gzip.compress(data))
            event = {"home": str(self.root), "project_id": "mercury-alpha", "launch_id": "l-test-2026",
                     "kind": "agent-message", "source": {"kind": kind, "digest": "sha256:" + digest}}
            with events.open("a") as handle:
                handle.write(json.dumps(event) + "\n")
        for _ in range(100):
            panes = self.request("snapshot", session=session)["panes"][:2]
            if all(pane["inputOff"] and pane["cutoffPauseError"] for pane in panes):
                break
            time.sleep(.05)
        else:
            self.fail("One pane's suspension failure prevented the other cutoff from running")

    def test_interrupt_leaves_tmux_copy_mode(self):
        sessions = {record["name"]: record["id"] for record in self.request("sessions")["sessions"]}
        alpha = sessions["mercury-alpha"]
        self.tmux("set-option", "-w", "-t", self.first, "remain-on-exit", "on")
        self.tmux("respawn-pane", "-k", "-t", self.first,
                  "stty -echo -icanon; printf 'Ready\\n'; od -An -t x1 -N 1; exec sleep 10")
        for _ in range(15):
            if "Ready" in self.tmux("capture-pane", "-pJ", "-t", self.first):
                break
            time.sleep(.1)
        self.assertIn("Ready", self.tmux("capture-pane", "-pJ", "-t", self.first))
        self.tmux("copy-mode", "-t", self.first)
        self.assertEqual(self.tmux("display-message", "-p", "-t", self.first, "#{pane_mode}"), "copy-mode")
        self.request("input", session=alpha, pane=self.first, input={"interrupt": True})
        self.assertEqual(self.tmux("display-message", "-p", "-t", self.first, "#{pane_in_mode}"), "0")
        for _ in range(15):
            capture = self.tmux("capture-pane", "-pJ", "-t", self.first)
            if re.search(r"\b1b\b", capture):
                break
            time.sleep(.1)
        self.assertRegex(capture, r"\b1b\b")

    def test_fullscreen_codex_does_not_prepend_old_shell_history(self):
        session = next(item["id"] for item in self.request("sessions")["sessions"]
                       if item["name"] == "mercury-beta")
        target = self.request("snapshot", session=session)["panes"][1]["id"]
        script = ("for n in $(seq 1 80); do echo OLD-STARTUP-$n; done; "
                  "printf '\\033[?1049h\\033[?1000h\\033[?1006h\\033[Hlive-review'; "
                  "stty -echo -icanon; exec cat >/dev/null")
        self.tmux("respawn-pane", "-k", "-t", target, script)
        for _ in range(30):
            if "live-review" in self.tmux("capture-pane", "-p", "-t", target):
                break
            time.sleep(.05)
        self.assertIn("OLD-STARTUP-1", self.tmux("capture-pane", "-p", "-S", "-", "-t", target))
        for options in ({}, {"reflow": "agents"}, {"reflow": target}):
            pane = self.request("snapshot", session=session, pane=target, history="1", **options)["panes"][1]
            self.assertTrue(pane["mouseScroll"])
            self.assertIn("live-review", pane["screen"])
            self.assertNotIn("OLD-STARTUP", pane["screen"])
            if options:
                self.assertEqual(pane["cursor"]["row"], 0)
        echo = self.request("input", session=session, pane=target,
                            input={"scroll": "up", "steps": 1, "echo": "history"})["pane"]
        self.assertNotIn("OLD-STARTUP", echo["screen"])
        self.assertIn("live-review", echo["screen"])
        self.assertEqual(echo["cursor"]["row"], 0)

    def test_fullscreen_scroll_is_delivered_as_mouse_input(self):
        sessions = {record["name"]: record["id"] for record in self.request("sessions")["sessions"]}
        alpha = sessions["mercury-alpha"]
        with self.assertRaises(HTTPError) as disabled:
            self.request("input", session=alpha, pane=self.first, input={"scroll": "up", "steps": 2})
        self.assertEqual(disabled.exception.code, 409)
        # Enable the same terminal modes used by the fullscreen Claude UI.
        # Capture the actual bytes. The tmux pane-exit banner can overwrite od's first row.
        output = self.root / "wheel"
        script = ("stty -echo -icanon; printf '\\033[?1049h\\033[?1000h\\033[?1006h'; "
                  f"exec head -c 22 > {shlex.quote(str(output))}")
        self.tmux("respawn-pane", "-k", "-t", self.first, script)
        for _ in range(15):
            pane = self.request("snapshot", session=alpha, pane=self.first)["panes"][0]
            if pane["mouseScroll"]:
                break
            time.sleep(.1)
        self.assertTrue(pane["mouseScroll"])
        self.tmux("set-option", "-w", "-t", self.first, "remain-on-exit", "on")
        self.request("input", session=alpha, pane=self.first, input={"scroll": "up", "steps": 2})
        for _ in range(15):
            if output.exists() and output.stat().st_size == 22:
                break
            time.sleep(.1)
        self.assertEqual(output.read_bytes(), b"\x1b[<64;25;7M" * 2)

    def test_asset_document_dates_filters_downloads_and_boundaries(self):
        sessions = {record["name"]: record["id"] for record in self.request("sessions")["sessions"]}
        session = sessions["mercury-alpha"]
        repo = self.root / "asset repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-qb", "main", str(repo)], check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=t@example.org",
                        "commit", "-qm", "base", "--allow-empty"], check=True)
        self.tmux("set-environment", "-t", "mercury-alpha", "MERCURY_REPO", str(repo))
        docs = repo / "notes"
        docs.mkdir()
        (repo / ".gitignore").write_text("private.txt\n")
        (docs / "private.txt").write_text("ignored")
        (docs / ".hidden.md").write_text("hidden")
        (docs / "code.py").write_text("code")
        (docs / "secret.pdf").symlink_to(self.root / "token")
        (repo / "linked").symlink_to(self.root)
        (repo / "old.md").write_text("old")
        os.utime(repo / "old.md", (1, 1))
        (docs / "new + résumé.MD").write_text("# New")
        (docs / "result.PDF").write_bytes(b"%PDF-1.4")
        (self.collab / "exports" / "table.csv").write_text("test")
        now = int(time.time())
        os.utime(docs / "result.PDF", (now + 2, now + 2))
        os.utime(docs / "new + résumé.MD", (now + 1, now + 1))
        latest = self.request("assets", session=session, scope="session")["entries"]
        self.assertEqual([item["name"] for item in latest[:2]], ["result.PDF", "new + résumé.MD"])
        self.assertIn("table.csv", [item["name"] for item in latest])
        self.assertNotIn("old.md", [item["name"] for item in latest])
        project = self.request("assets", session=session, scope="project")["entries"]
        self.assertEqual({i["name"] for i in project},
                         {"old.md", "result.PDF", "new + résumé.MD", "report + notes.txt", "table.csv"})
        self.assertEqual([i["name"] for i in self.request("assets", session=session, scope="session",
                                                          kind="markdown")["entries"]], ["new + résumé.MD"])
        path = latest[1]["path"]
        self.assertEqual(self.request("file", session=session, scope="session", path=path, download="1"), b"# New")
        key = path.split("/")[0]
        for route, name in [("file", "notes/private.txt"), ("file", "notes/code.py"), ("file", "notes/secret.pdf"),
                            ("file", "notes/.hidden.md"), ("file", "linked/data.md"), ("file", "../token"),
                            ("assets", "notes")]:
            with self.assertRaises(HTTPError):
                query = {"scope": "project"} if route == "file" else {}
                self.request(route, session=session, path=key + "/" + name, **query)
        with self.assertRaises(HTTPError):
            self.request("file", session=sessions["mercury-beta"], scope="project", path=path)
        for bad in ({"scope": "other"}, {"scope": "task", "kind": "all-files"}):
            with self.assertRaises(HTTPError):
                self.request("assets", session=session, **bad)
        (docs / "new + résumé.MD").unlink()
        (docs / "new + résumé.MD").symlink_to(self.root / "token")
        with self.assertRaises(HTTPError):
            self.request("file", session=session, scope="project", path=path)

    def test_asset_export_limits_and_task_evidence(self):
        session = next(s["id"] for s in self.request("sessions")["sessions"] if s["name"] == "mercury-alpha")
        shared = self.collab / "artifacts"
        (shared / "T-2").mkdir()
        (shared / "T-2" / "figure.png").write_bytes(b"test")
        (shared / "unrelated.md").write_text("unrelated")
        (self.collab / "state/workflow.json").write_text(json.dumps({
            "task": {"launch": "l-test-2026", "id": "T-2"},
            "delivery": {"evidence": {"review": "artifacts/report + notes.txt"}}}))
        response = self.request("assets", session=session, scope="task")
        self.assertIn("shared files only", response["notice"])
        self.assertEqual({entry["name"] for entry in response["entries"]}, {"report + notes.txt", "figure.png"})
        large = shared / "large.pdf"
        with large.open("wb") as output:
            output.truncate(17 * 1024 * 1024)
        entry, = self.request("assets", session=session, scope="project", kind="pdf")["entries"]
        with self.assertRaises(HTTPError) as preview:
            self.request("file", session=session, path=entry["path"])
        self.assertEqual(preview.exception.code, 413)
        self.assertEqual(len(self.request("file", session=session, path=entry["path"], download="1")), large.stat().st_size)
        with large.open("wb") as output:
            output.truncate(65 * 1024 * 1024)
        with self.assertRaises(HTTPError) as overflow:
            self.request("file", session=session, path=entry["path"], download="1")
        self.assertEqual(overflow.exception.code, 413)
        for index in range(2001):
            path = shared / f"file-{index}.md"
            path.touch()
            os.utime(path, (index, index))
        listing = self.request("assets", session=session, scope="project", kind="markdown")
        self.assertTrue(listing["truncated"])
        self.assertEqual(len(listing["entries"]), 2000)
        self.assertEqual(listing["entries"][0]["name"], "unrelated.md")
        self.assertEqual(listing["entries"][-1]["name"], "file-2.md")
        for order, first in (("oldest", "file-0.md"), ("name-asc", "file-0.md"),
                             ("name-desc", "unrelated.md"), ("newest", "unrelated.md")):
            page = self.request("assets", session=session, scope="project", kind="markdown", order=order)
            self.assertEqual(page["entries"][0]["name"], first)
            self.assertTrue(page["truncated"])
        found = self.request("assets", session=session, scope="project", reference="file-0.md")
        self.assertEqual([item["name"] for item in found["entries"]], ["file-0.md"])
        single = self.request("assets", session=session, scope="project", kind="pdf")
        self.assertFalse(single["truncated"])
        self.assertEqual([item["path"] for item in single["entries"]], [entry["path"]])
        self.assertEqual(single["entries"][0]["size"], large.stat().st_size)

    def test_sort_assets_and_resolve_shared_documents(self):
        sessions = {s["name"]: s["id"] for s in self.request("sessions")["sessions"]}
        session = sessions["mercury-alpha"]
        folder = self.root / "second checkout"
        folder.mkdir()
        chosen = folder / "DIFFERENCES.md"
        chosen.write_text("# First")
        (folder / "sibling.md").write_text("not shared")
        (self.collab / "artifacts" / chosen.name).write_text("other")

        def configure(value):
            self.tmux("set-option", "-t", "mercury-alpha", "@mercury-remote-documents", json.dumps(value))

        def lookup(reference, scope="project"):
            return self.request("assets", session=session, scope=scope, reference=reference)["entries"]

        self.assertEqual(lookup(str(chosen)), [])
        configure([str(chosen)])
        entry, = lookup(str(chosen), "session")
        self.assertEqual(lookup("./second checkout/DIFFERENCES.md"), [entry])
        self.assertEqual(len(lookup(chosen.name)), 2)
        self.assertEqual(lookup("sibling.md"), [])
        self.assertEqual(lookup(str(chosen), "task"), [])
        chosen.write_text("# Revised")
        key = entry["path"].split("/")[0]
        self.assertEqual(self.request("file", session=session, path=entry["path"]), b"# Revised")
        for sid, path in [(session, key + "/sibling.md"), (session, key + "/dir/" + chosen.name),
                          (sessions["mercury-beta"], entry["path"])]:
            with self.assertRaises(HTTPError) as denied:
                self.request("file", session=sid, path=path, scope="project")
            self.assertEqual(denied.exception.code, 404)
        for invalid in ["../report.md", "./", "/", "a/.secret.md", "x" * 4097]:
            with self.assertRaises(HTTPError):
                lookup(invalid)
        for value in ["bad", [{}], ["/.secret.md"], ["../secret.md"], ["/x.py"], [str(chosen)] * 129]:
            configure(value)
            with self.assertRaises(HTTPError) as invalid:
                lookup("DIFFERENCES.md")
            self.assertEqual(invalid.exception.code, 409)
        configure([str(chosen)] * 128)
        self.assertEqual(len(lookup(str(chosen))), 1)
        chosen.unlink()
        chosen.symlink_to(self.root / "token")
        self.assertEqual(lookup(str(chosen)), [])
        with self.assertRaises(HTTPError):
            self.request("file", session=session, path=entry["path"])
        chosen.unlink()
        folder.rename(self.root / "moved")
        folder.symlink_to(self.root / "moved")
        (self.root / "moved" / chosen.name).write_text("different tree")
        self.assertEqual(lookup(str(chosen)), [])
        with self.assertRaises(HTTPError):
            self.request("file", session=session, path=entry["path"])

    def test_published_note_permissions(self):
        root = Path.home() / ".mercury/projects/current"
        path = root / "notes/codex/report.md"
        def index(text, **kwargs):
            message = {"direction": "reply", "text": text, "at": 8, **kwargs}
            return list(relay.referenced_notes(root, "codex", [message], 5).values())

        for ref in (str(path), "~/.mercury/projects/current/notes/codex/report.md", "./notes/codex/report.md",
                    "[Review](notes/codex/report.md)", "See notes/codex/report.md."):
            self.assertEqual(index(ref), [path])
        self.assertEqual(index("`notes/codex/two words.md`"), [path.with_name("two words.md")])
        for body in ("", "report.md", "notes/claude-code/private.md", "notes/codex/../../state/s.md",
                     "notes/codex/a.key", "notes/codex/.private.md", "/another/notes/codex/report.md",
                     "/a/notes/codex/unrelated.md", "https://host/notes/codex/test.md"):
            self.assertEqual(index(body), [])
        for ignored in ({"direction": "peer"}, {"direction": "prompt"}, {"at": 2}, {"embedded": True}):
            self.assertEqual(index(str(path), **ignored), [])
        self.assertEqual(len(index(" ".join(f"notes/codex/{i}.md" for i in range(129)))), 128)

    def test_folder_then_note_list(self):
        root = Path.home() / ".mercury/projects/current"
        folder = root / "notes/claude-code"
        header = f"Files are in `{folder}/`:"
        bullets = "- `summary.pdf`\n- `engineering summary.pdf`"

        def index(*texts, **fields):
            messages = [{"direction": "reply", "text": text, "at": 8, **fields} for text in texts]
            return list(relay.referenced_notes(root, "claude-code", messages, 5).values())

        expected = [folder / "summary.pdf", folder / "engineering summary.pdf"]
        self.assertEqual(index(header + "\n" + bullets), expected)
        self.assertEqual(index("`notes/claude-code/`:\r\n\r\n" + bullets), expected)
        self.assertEqual(index(header, bullets), [])
        for other in ("", "Files in `notes/codex/`:", "Files in `/other/notes/claude-code/`:",
                      header + "\nOther files", "> " + header, "```\n" + header):
            self.assertEqual(index(other + "\n" + bullets), [])
        for name in ("../secret.md", "nested/file.pdf", ".hidden.pdf", "secret.key", "file.bin", "/file.pdf"):
            self.assertEqual(index(header + f"\n- `{name}`"), [])
        for fields in ({"direction": "prompt"}, {"direction": "peer"}, {"embedded": True},
                       {"id": relay.CURRENT_QUESTION}, {"at": 2}):
            self.assertEqual(index(header + "\n" + bullets, **fields), [])
        self.assertEqual(index(header + "\n" + bullets + "\n\n- `unrelated.pdf`"), expected)
        self.assertEqual(len(index(header + "".join(f"\n- `{i}.pdf`" for i in range(129)))), 128)

    def test_session_note_preview(self):
        sessions = {s["name"]: s["id"] for s in self.request("sessions")["sessions"]}
        session = sessions["mercury-alpha"]
        collab = self.root / ".mercury/projects/test"
        notes = collab / "notes/claude-code"
        notes.mkdir(parents=True)
        report = notes / "report.md"
        report.write_text("# Report")
        (notes / "summary.pdf").write_bytes(b"%PDF-1.7\n%%EOF")
        (notes / "other.md").write_text("private")
        self.tmux("set-environment", "-t", "mercury-alpha", "MERCURY_COLLAB", str(collab))
        audit = self.audit / "events" / datetime.now(timezone.utc).strftime("%Y/%m/%Y-%m-%d.ndjson")
        audit.parent.mkdir(parents=True)
        event = {"event_id": "example", "home": str(self.root), "project_id": "mercury-alpha",
                 "launch_id": "l-test-2026", "kind": "agent-message", "source": {"kind": "claude-jsonl"},
                 "ts": datetime.now(timezone.utc).isoformat(),
                 "content": {"inline": f"**File:** `{report}`\nFiles in `{notes}/`:\n- `summary.pdf`"}}
        audit.write_text(json.dumps(event) + "\n")
        def listing(ref):
            return self.request("assets", session=session, scope="project", reference=ref)["entries"]
        for _ in range(50):
            if listing(str(report)):
                break
            time.sleep(0.2)
        entry, = listing(str(report))
        pdf, = listing("summary.pdf")
        self.assertEqual(self.request("file", session=session, path=pdf["path"]), b"%PDF-1.7\n%%EOF")
        self.assertEqual(listing("other.md"), [])
        self.assertEqual(listing("report.md"), [entry])
        self.assertEqual(listing(str(notes / "other.md")), [])
        self.assertEqual(self.request("file", session=session, path=entry["path"]), b"# Report")
        with self.assertRaises(HTTPError):
            self.request("file", session=sessions["mercury-beta"], path=entry["path"])
        report.unlink()
        report.symlink_to(notes / "other.md")
        self.assertEqual(listing(str(report)), [])
        with self.assertRaises(HTTPError):
            self.request("file", session=session, path=entry["path"])

    def test_asset_sort_permutations(self):
        items = [{"name": name, "path": str(i), "directory": i == 2, "modified": i}
                 for i, name in enumerate(("b.md", "a.md", "folder", "C.md"))]
        for order in ("name-asc", "name-desc", "oldest", "newest"):
            expected = sorted(items, key=lambda item: item["name"].casefold() if order.startswith("name")
                              else item["modified"], reverse=order in ("newest", "name-desc"))
            expected.sort(key=lambda item: not item["directory"])
            for i in range(len(items)):
                self.assertEqual(relay.rank_assets(items[i:] + items[:i], order)["entries"], expected)
            self.assertEqual(relay.rank_assets([], order)["entries"], [])
        with self.assertRaises(relay.RelayError):
            relay.rank_assets(items, "unrecognized")

    def test_asset_rotation_during_read(self):
        path = self.root / "missing.md"
        path.mkdir()
        self.assertEqual(list(relay.pinned_entries({"pin": path})), [])
        with self.assertRaises(relay.RelayError):
            relay.read_asset(self.root, [path.name], 10)
        with mock.patch.object(relay, "open_asset", side_effect=relay.RelayError(503, "Unavailable")):
            with self.assertRaises(relay.RelayError):
                list(relay.pinned_entries({"pin": path}))
        file = self.root / "growing.md"
        file.write_bytes(b"abcd")
        original = os.fstat

        def grow(fd):
            before = original(fd)
            with file.open("ab") as output:
                output.write(b"e")
            return before

        with mock.patch.object(os, "fstat", side_effect=grow):
            with self.assertRaises(relay.RelayError) as too_large:
                relay.read_asset(self.root, [file.name], 4)
            self.assertEqual(too_large.exception.status, 413)
        (path / os.fsdecode(b"bad-\xff")).touch()
        self.assertEqual(relay.browse({"root": path}, "root")["entries"], [])

    def test_asset_nested_exports_and_rotating_directories(self):
        root = self.collab / "artifacts"
        nested = root / "reports"
        nested.mkdir()
        (nested / "summary.md").write_text("summary")
        (root / "rotating").mkdir()
        roots = {"outer": root, "inner": nested}
        original = relay.open_asset

        def rotate(folder, parts, directory):
            if parts == ("rotating",):
                (folder / "rotating").rmdir()
                (folder / "rotating").symlink_to(self.root)
            return original(folder, parts, directory)

        with mock.patch.object(relay, "open_asset", side_effect=rotate):
            paths = sorted(item["path"] for item in relay.shared_documents(roots, None))
        self.assertEqual(paths, ["inner/summary.md", "outer/report + notes.txt"])
        review = mock.Mock(root=self.collab)
        names = ["artifacts/reports/summary.md"]
        self.assertEqual(list(relay.project_documents(review, roots, names, None)), [])
        changed, = relay.project_documents(review, roots, names, ("task-1", set()))
        self.assertEqual(changed["name"], "summary.md")

    def test_voice_offer_only_submits_once_to_same_agent_and_empty_prompt(self):
        mercury = relay.Mercury(str(self.root / "tmux"), {}, self.audit, self.root / "limits.json")
        session = next(s for s in mercury.inventory().values() if s["name"] == "mercury-alpha")
        pane = dict(id=self.first, role="claude-code", command="claude", pid="123", mode="",
                    inputOff=False, cutoffReason=None, status="Running", dead=False, x=2, y=1)
        screen = "1. First     2. Second\n❯ \n─────\n"
        with mock.patch.object(mercury, "panes", return_value=[pane]), mock.patch.object(
                mercury, "tmux", return_value=screen) as tmux:
            def offer():
                view = dict(pane)
                mercury.offer_voice(session, view)
                return {"voice": view["voiceOffer"], "message": "Option 2"}

            def reject(event):
                tmux.reset_mock()
                with self.assertRaises(relay.RelayError):
                    mercury.send(session, self.first, event)
                self.assertTrue(all(call.args[0] == "capture-pane" for call in tmux.call_args_list))

            event = offer()
            mercury.send(session, self.first, event)
            self.assertEqual([call.args[0] for call in tmux.call_args_list].count("paste-buffer"), 1)
            tmux.assert_called_with("send-keys", "-t", self.first, "Enter")
            reject(event)
            for bad in ("", "/exit", " !ls", "one\ntwo", "x" * 501, None, 1):
                reject(dict(offer(), message=bad))
            reject(dict(offer(), key="Enter"))
            reject(dict(offer(), voice=None))
            event = offer()
            with mock.patch("relay.time.monotonic", return_value=time.monotonic() + 61):
                reject(event)
            for change in (dict(pid="124"), dict(command="cat"), dict(status="Exited"), dict(inputOff=True),
                           dict(mode="copy-mode"), dict(cutoffReason="manual"), dict(x=4), dict(y=10)):
                event = offer()
                with mock.patch.dict(pane, change):
                    reject(event)
            for replacement in ("Different question\n❯ \n─────\n", "Ask\n❯ 1. Yes\n", "Draft\n❯ \ncontinued",
                                "Press enter to confirm\n❯ \n─────\n"):
                event = offer()
                tmux.return_value = replacement
                reject(event)
                tmux.return_value = screen

    def test_voice_claude_suggestion_requires_styled_empty_composer(self):
        mercury = relay.Mercury(str(self.root / "tmux"), {}, self.audit, self.root / "limits.json")
        session = {"id": "sample"}
        pane = dict(id=self.first, role="claude-code", command="claude", pid="123", mode="",
                    inputOff=False, cutoffReason=None, status="Running", dead=False, x=2, y=1)
        screen = "─────\n❯\xa0review this\n─────\n"
        dim = "\x1b[39m❯\xa0\x1b[2mreview this\x1b[0m"
        cursor = "\x1b[39m❯\xa0\x1b[7mr\x1b[0;2meview this\x1b[0m"

        def state(styled, plain=screen):
            with mock.patch.object(mercury, "tmux", side_effect=[plain, "─────\n" + styled + "\n─────\n"]):
                return mercury.voice_state(session, pane)

        self.assertIsNotNone(state(dim))
        self.assertEqual(state(dim), state(cursor))
        for draft in ("❯\xa0review this", "❯\xa0r\x1b[2meview this\x1b[0m",
                      dim.replace("review", "change"), dim.replace("2m", "1m"), dim + " draft"):
            self.assertIsNone(state(draft))
        for blocked in ("esc to interrupt", "enter to confirm", "esc to cancel"):
            self.assertIsNone(state(dim, screen + blocked))
        self.assertIsNone(state(dim, screen.replace("─────", "menu", 1)))
        self.assertIsNone(state(dim, screen.replace("this\n", "this\ncontinued\n")))
        pane["x"] = 3
        self.assertIsNone(state(dim))

    def test_asset_scope(self):
        sessions = {record["name"]: record["id"] for record in self.request("sessions")["sessions"]}
        alpha = sessions["mercury-alpha"]
        folders = {entry["name"]: entry["path"] for entry in self.request("assets", session=alpha)["entries"]}
        self.assertEqual(set(folders), {"artifacts", "exports"})
        root = folders["artifacts"]
        report, = self.request("assets", session=alpha, path=root)["entries"]
        self.assertEqual(report["name"], "report + notes.txt")
        self.assertEqual(self.request("file", session=alpha, path=report["path"]), b"Mercury report")
        for path in (root + "/../token", root + "/escape", root + "/.private"):
            with self.assertRaises(HTTPError) as unavailable:
                self.request("file", session=alpha, path=path)
            self.assertEqual(unavailable.exception.code, 404)
        with self.assertRaises(HTTPError) as other_session:
            self.request("assets", session=sessions["mercury-beta"], path=folders["exports"])
        self.assertEqual(other_session.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
