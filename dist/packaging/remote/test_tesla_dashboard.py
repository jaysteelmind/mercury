"""Check the one-way parked dashboard using only synthetic Mercury records."""
from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import tesla_dashboard as dashboard

ADDRESS = ("relay.example.org", 8444)
SESSION = {"name": "private-tmux", "project": "Research", "id": "private-launch&pane=%2"}
REPLY = {"direction": "reply", "text": "Which option?**"}
PANE = {"role": "claude-code", "status": "Running", "screen": "private-terminal",
        "messages": [{"direction": "prompt", "text": "private-input"}, REPLY,
                     {"direction": "peer", "text": "private-handoff"}],
        "usageMeters": {"rate": {"value": 12, "max": 10, "level": "red"}}}
SNAPSHOT = {"lead": "claude-code", "panes": [PANE, {"role": "mercury-live"}],
            "signals": [{"level": "ALERT", "text": "private-notice"}, {"level": "ALARM"}]}


class DashboardTest(unittest.TestCase):
    def test_configured_https_only(self):
        self.assertEqual(dashboard.relay_address("https://relay.example.org:8444/"), ADDRESS)
        self.assertEqual(dashboard.relay_address("https://example.org")[1], 443)
        for value in ("", "http://host", "https://user@host", "https://host/path", "https://host?x",
                      "https://host#id", "https://host:0", "https://host:70000", "https://["):
            with self.subTest(value=value), self.assertRaises(ValueError):
                dashboard.relay_address(value)

    def test_only_status_published(self):
        with patch("tesla_dashboard.HTTPSConnection") as connection:
            client = connection.return_value
            response = client.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.read.side_effect = [json.dumps(value).encode() for value in ({"sessions": [SESSION]}, SNAPSHOT)]
            data = dashboard._collect([ADDRESS], False)
            self.assertEqual(client.request.call_args_list[0].args, ("GET", "/v1/sessions"))
            self.assertEqual(client.request.call_args_list[1].args,
                             ("GET", "/v1/snapshot?session=private-launch%26pane%3D%252&reflow=visible"))
            self.assertEqual(client.close.call_count, 2)
        self.assertNotIn("private-", json.dumps(data))
        self.assertNotIn(REPLY["text"], json.dumps(data))
        session, = data["sessions"]
        self.assertEqual(session["signal"], "ALARM")
        agent, = session["agents"]
        self.assertTrue(agent["question"])
        self.assertIsNone(agent["total"])
        self.assertEqual(agent["rate"], {"percent": 100, "level": "red"})

    def test_optional_reply_and_questions(self):
        for text, pending in [("Try https://example.org/?q=1", False), ("Ready？", True), ("", False)]:
            pane = {**PANE, "messages": [{**REPLY, "text": text}]}
            self.assertEqual(dashboard._agent(pane, False)["question"], pending)
        pane = {**PANE, "messages": [{**REPLY, "id": dashboard.CURRENT_QUESTION}]}
        self.assertNotIn("reply", dashboard._agent(pane, True))
        pane["messages"] = [{**REPLY, "text": "a" * 421}, {"direction": "prompt", "text": "private-input"}]
        agent = dashboard._agent(pane, True)
        self.assertFalse(agent["question"])
        self.assertEqual(agent["reply"], "a" * 420 + "…")
        self.assertIsNone(dashboard._meter({"max": 0, "value": 2}))
        self.assertIsNone(dashboard._meter({"max": 10, "value": False}))

    def test_partial_and_failed_refresh(self):
        for invalid in (None, [], {}, 0, False):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                dashboard._session(ADDRESS, {**SESSION, "id": invalid}, False)
        with patch("tesla_dashboard._read", side_effect=[TimeoutError(), {"sessions": [SESSION, SESSION]},
                                                       OSError(), SNAPSHOT, {"sessions": {}}]), redirect_stderr(StringIO()):
            data = dashboard._collect([ADDRESS, ADDRESS, ADDRESS], False)
            self.assertEqual((data["failures"], len(data["sessions"])), (3, 1))
        with patch("tesla_dashboard.HTTPSConnection") as connection:
            client = connection.return_value
            response = client.getresponse.return_value.__enter__.return_value
            response.status = 302
            with self.assertRaises(OSError):
                dashboard._read(ADDRESS, "sessions")
            client.close.assert_called_once()
            response.status = 200
            response.read.return_value = b"123"
            with patch.object(dashboard, "MAX_RESPONSE", 2), self.assertRaises(ValueError):
                dashboard._read(ADDRESS, "sessions")

    def test_static_site_lifetime(self):
        with tempfile.TemporaryDirectory() as root:
            site = Path(root) / "status"

            def stop(_):
                self.assertEqual(site.stat().st_mode & 0o777, 0o700)
                self.assertEqual({p.name for p in site.iterdir()},
                                 {"status.json", "dashboard.js", "dashboard.css", "index.html", "mark.svg"})
                self.assertEqual(json.loads((site / "status.json").read_text())["sessions"], [])
                raise KeyboardInterrupt

            args = ["tesla_dashboard.py", "--site", str(site), "--relay", "https://relay.example.org"]
            with patch("sys.argv", args), patch("tesla_dashboard._read", return_value={"sessions": []}), \
                    patch("time.sleep", side_effect=stop):
                dashboard.main()
                self.assertFalse(site.exists())
                site.mkdir()
                with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                    dashboard.main()
                self.assertTrue(site.is_dir())
