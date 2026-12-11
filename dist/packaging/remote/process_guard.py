"""Suspend a pane's process tree with PID-reuse-safe, persistent ownership."""

import json
import os
from pathlib import Path
import signal
import time

OPTION = "@mercury-usage-paused-processes"
ERROR_OPTION = "@mercury-usage-pause-error"
SHELLS = {"sh", "bash", "zsh", "fish", "dash", "ksh", "tcsh"}


def process_record(pid):
    try:
        root = Path("/proc", str(pid))
        fields = (root / "stat").read_text().rsplit(")", 1)[1].split()
        return {"pid": int(pid), "parent": int(fields[1]), "start": fields[19],
                "state": fields[0], "uid": root.stat().st_uid,
                "command": (root / "comm").read_text().strip()}
    except (OSError, ValueError, IndexError):
        return None


def process_tree(root):
    records = {}
    children = {}
    for path in Path("/proc").iterdir():
        if not path.name.isdecimal():
            continue
        record = process_record(path.name)
        if record:
            records[record["pid"]] = record
            children.setdefault(record["parent"], []).append(record["pid"])
    pending = [int(root)]
    result = []
    for pid in pending:
        if pid in records:
            result.append(records[pid])
            pending.extend(children.get(pid, ()))
    return result


def signal_process(pid, start, action):
    # A pidfd pins the process, so a reused PID cannot receive the signal.
    try:
        descriptor = os.pidfd_open(pid)
    except ProcessLookupError:
        return
    try:
        record = process_record(pid)
        if record and record["start"] == start and record["state"] != "Z":
            if record["uid"] != os.getuid() or pid == os.getpid():
                raise PermissionError("Process is outside the relay user's control")
            signal.pidfd_send_signal(descriptor, action)
    except ProcessLookupError:
        pass
    finally:
        os.close(descriptor)


class ProcessGuard:
    def __init__(self, tmux):
        self.tmux = tmux

    def saved(self, pane):
        raw = self.tmux("show-option", "-pqv", "-t", pane, OPTION).strip()
        records = json.loads(raw) if raw else {}
        if not isinstance(records, dict) or any(
            not pid.isdecimal() or not 0 < int(pid) < 2**31 or
            not isinstance(start, str) or not start.isdecimal()
            for pid, start in records.items()
        ):
            raise ValueError("Invalid saved process identities")
        return records

    def pause(self, pane, root):
        if not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
            raise OSError("Linux process handles are unavailable")
        records = self.saved(pane)
        # Stop parents first, then rescan for children forked during the first pass.
        for _ in range(5):
            tree = process_tree(root)
            if any(record["pid"] == os.getpid() for record in tree):
                raise PermissionError("The relay cannot suspend its own process tree")
            # tmux automatically continues its direct child after SIGSTOP.
            # Mercury keeps a waiting shell at pane_pid; stop its descendants.
            # An exec-replaced launcher cannot provide this guarantee.
            if tree and tree[0]["command"] not in SHELLS:
                raise OSError("Start this agent through Mercury's waiting shell launcher")
            from codex_native import shared_server_client
            if any(record["command"] == "codex" and shared_server_client(record["pid"]) for record in tree):
                raise OSError("Codex work is owned by a shared server outside this pane")
            added = False
            foreign = False
            for record in tree[1:]:
                if record["state"] in ("Z", "T", "t"):
                    continue  # Do not take ownership of a process paused elsewhere.
                if record["uid"] != os.getuid():
                    foreign = True
                    continue
                pid = str(record["pid"])
                if records.get(pid) != record["start"]:
                    records[pid] = record["start"]
                    added = True
            if added:
                # Save before signaling so a relay restart can still resume exactly these processes.
                self.tmux("set-option", "-p", "-t", pane, OPTION, json.dumps(records))
            for pid, start in records.items():
                signal_process(int(pid), start, signal.SIGSTOP)
            if not added:
                pending = [record for pid, start in records.items()
                           if (record := process_record(pid)) and record["start"] == start
                           and record["state"] not in ("T", "t", "Z")]
                if pending:
                    time.sleep(.01)
                    continue
                if foreign:
                    raise PermissionError("A pane process is owned by another user")
                return
        raise OSError("The pane process tree kept changing during suspension")

    def resume(self, pane):
        for pid, start in self.saved(pane).items():
            signal_process(int(pid), start, signal.SIGCONT)
