#!/usr/bin/env -S nix shell -f <nixpkgs> python3 --command python3
#    This file is part of lockd, the daemon of the luftschleuse2 project.
#
#    See https://github.com/muccc/luftschleuse2 for more information.
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.
"""lockd-monitor: analyse lockd's log and state files in a terminal UI.

Only uses the standard library, so it also runs standalone:
    ./monitor.py --listen          (NixOS: python3 comes via nix shell)
    python3 monitor.py --listen    (anywhere else)

Log sources (pick one):
    --listen            receive lockd's syslog datagrams on UDP 127.0.0.1:23514
                        (nothing else may be bound to the port)
    --file DUMP         read a capture: tcpdump -A text or plain log lines
    --stdin             read the same formats from stdin, e.g.
                        tcpdump -l -i lo -A udp port 23514 | lockd-monitor --stdin

State files (tab "Files"): *_rx_seq.log and lockd.cfg in --root (default
/root) and its direct subdirectories (backups). Keys are never shown, only
a short hash per door, to spot changed keys.

--report prints a text summary instead of the TUI (with --file/--stdin).
--command CMD sends one command to lockd (like the SSH users open, close,
...) and prints the reply; in the TUI, "x" opens the command menu.
--status additionally polls lockd's UDP "status" query. Only use it with a
lockd that supports it: older versions treat "status" as a command, which
blocks real commands for 2 seconds.
"""

import argparse
import collections
import configparser
import curses
import datetime
import glob
import hashlib
import json
import os
import queue
import re
import socket
import statistics
import sys
import threading
import time

SYSLOG_PORT = 23514
COMMAND_PORT = 2323
SEVERITY = {
    0: "EMERG",
    1: "ALERT",
    2: "CRIT",
    3: "ERROR",
    4: "WARN",
    5: "NOTICE",
    6: "INFO",
    7: "DEBUG",
}
# lockd's UDP commands (command.py). The SSH forced-command users on the
# Pi send the same: open -> unlock, openfront -> unlockfront, close -> lock.
COMMANDS = (
    ("unlock", "unlock the Back Door for 5 s (ssh: open)"),
    ("unlockfront", "unlock the Front Door for 5 s (ssh: openfront)"),
    ("lock", "lock all doors, state CLOSED (ssh: close)"),
    ("down", "state DOWN"),
    ("closed", "state CLOSED"),
    ("member", "state MEMBER"),
    ("public", "state PUBLIC"),
    ("bell_code_front", "bell code at the Front Door"),
    ("bell_code_back", "bell code at the Back Door"),
)
DEFAULT_ADDRESSES = {"A": "Front Door", "B": "Back Door"}
MASTER_ADDRESS = "0"

TCPDUMP_HEADER = re.compile(r"^(\d\d:\d\d:\d\d\.\d+) IP .*UDP, length \d+\s*$", re.M)
PRIORITY = re.compile(r"<(\d{1,3})>")


# --------------------------------------------------------------------------
# Log input


class LogMessage:
    __slots__ = ("time", "severity", "text")

    def __init__(self, time_, severity, text):
        self.time = time_
        self.severity = severity
        self.text = text


def _split_priority(payload):
    """Return (severity, text) from '<PRI>text', or (7, payload)."""
    m = PRIORITY.search(payload)
    if not m:
        return 7, payload.strip()
    severity = int(m.group(1)) % 8
    text = payload[m.end() :].replace("\x00", "").strip()
    return severity, text


def _clock_to_epoch(clock, base_date):
    t = datetime.datetime.strptime(clock, "%H:%M:%S.%f").time()
    return datetime.datetime.combine(base_date, t).timestamp()


def parse_capture(text, base_date=None):
    """Parse `tcpdump -A` output or plain log lines into LogMessages."""
    if base_date is None:
        base_date = datetime.date.today()
    headers = list(TCPDUMP_HEADER.finditer(text))
    if not headers:
        # Plain lines, e.g. from socat/syslog-receiver. No timestamps.
        now = time.time()
        return [
            LogMessage(now, *_split_priority(line))
            for line in text.replace("\x00", "\n").splitlines()
            if line.strip()
        ]

    messages = []
    for i, h in enumerate(headers):
        end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        body = text[h.end() : end]
        m = PRIORITY.search(body)
        if not m:
            continue
        # A payload may contain newlines; join them back into one message.
        payload = body[m.start() :].replace("\n", " ")
        severity, msg = _split_priority(payload)
        messages.append(
            LogMessage(_clock_to_epoch(h.group(1), base_date), severity, msg)
        )
    return messages


class SourceThread(threading.Thread):
    """Input thread that records why it stopped, for the TUI title bar."""

    def __init__(self):
        super().__init__(daemon=True)
        self.error = None
        self.finished = False

    def run(self):
        try:
            self.receive()
        except Exception as e:  # shown in the TUI, the UI keeps running
            self.error = "%s: %s" % (type(e).__name__, e)
        finally:
            self.finished = True

    def receive(self):
        raise NotImplementedError


class StreamCaptureReader(SourceThread):
    """Incrementally parse a tcpdump -A stream (stdin) into a queue."""

    def __init__(self, stream, out):
        super().__init__()
        self.stream = stream
        self.out = out

    def receive(self):
        clock = None
        body = []

        def flush():
            if clock is None or not body:
                return
            payload = " ".join(body)
            if PRIORITY.search(payload):
                severity, text = _split_priority(
                    payload[PRIORITY.search(payload).start() :]
                )
                when = _clock_to_epoch(clock, datetime.date.today())
                self.out.put(LogMessage(when, severity, text))

        for line in self.stream:
            line = line.rstrip("\n")
            m = TCPDUMP_HEADER.match(line)
            if m:
                flush()
                clock, body = m.group(1), []
            elif clock is None:
                # Plain log lines
                if line.strip():
                    self.out.put(LogMessage(time.time(), *_split_priority(line)))
            else:
                body.append(line)
        flush()


class SyslogListener(SourceThread):
    """Receive lockd's SysLogHandler datagrams."""

    def __init__(self, host, port, out):
        super().__init__()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((host, port))
        self.out = out

    def receive(self):
        while True:
            data, _ = self.sock.recvfrom(65535)
            severity, text = _split_priority(data.decode("utf-8", "replace"))
            self.out.put(LogMessage(time.time(), severity, text))


# --------------------------------------------------------------------------
# Analysis


def _int_list(s):
    try:
        return [int(x) for x in s.split(",") if x.strip()]
    except ValueError:
        return []


def _seq(data):
    if len(data) < 4:
        return None
    return data[0] | data[1] << 8 | data[2] << 16 | data[3] << 24


RE_TX = re.compile(r"^(?P<door>.+?):? Msg to door: \[(?P<data>[^\]]*)\]")
RE_RX = re.compile(r"^Received data from address b'(?P<addr>.)' ?:\[(?P<data>[^\]]*)\]")
RE_DECODED = re.compile(r"^Decoded message: \[(?P<data>[^\]]*)\]")
RE_STATE = re.compile(
    r"^(?P<door>.+?): Door state( changed)?: (?P<state>.*?) Voltage=(?P<v>[\d.]+) V"
)
RE_DESIRED = re.compile(r"^(?P<door>.+?): Desired door state: (?P<state>\w+)")
RE_BADLEN = re.compile(r"^(?P<door>.+?): The received message is not 16 bytes long")
RE_SEQ_NOT_OK = re.compile(r"^(?P<door>.+?): Seq (?P<seq>\d+) not ok")
RE_SYNC = re.compile(r"^(?P<door>.+?): Sync packet with seq: (?P<seq>\d+)")
RE_MASTER_V = re.compile(r"^Master state: Voltage=(?P<v>[\d.]+) V")
RE_DISPLAY = re.compile(r"^Display: (?P<what>prep|disp) (?P<t>[\d.]+)")


class DoorStats:
    def __init__(self, name, address):
        self.name = name
        self.address = address
        self.tx = 0
        self.tx_sync = 0
        self.last_tx_time = None
        self.last_tx_seq = None
        self.rx = 0
        self.rx_bad = 0
        self.decoded = 0
        self.lost = 0
        self.last_rx_seq = None
        self.seq_backwards = 0
        self.seq_not_ok = 0
        self.sync_received = 0
        self.latency_good = collections.deque(maxlen=500)
        self.latency_bad = collections.deque(maxlen=500)
        self.last_rx_time = None
        self.state = None
        self.desired = None
        self.voltage = None
        self.state_changes = 0

    @property
    def silent(self):
        return self.tx > 3 and self.rx == 0

    def loss_percent(self):
        expected = self.decoded + self.lost
        return 100.0 * self.lost / expected if expected else 0.0


class Analyzer:
    def __init__(self, addresses=None):
        self.addresses = dict(addresses or DEFAULT_ADDRESSES)
        self.doors = {}
        for addr, name in self.addresses.items():
            self.doors[name] = DoorStats(name, addr)
        self.messages = collections.deque(maxlen=5000)
        self.events = collections.deque(maxlen=1000)
        self.total = 0
        self.by_severity = collections.Counter()
        self.first_time = None
        self.last_time = None
        self.last_rx_addr = None
        self.master_tx = 0
        self.master_rx = 0
        self.master_voltage = None
        self.master_buttons = None
        self.display_refreshes = 0
        self.display_times = collections.deque(maxlen=100)
        self.parse_errors = 0

    def door(self, name, address=None):
        if name not in self.doors:
            self.doors[name] = DoorStats(name, address or "?")
        return self.doors[name]

    def event(self, msg, text, level="notice"):
        self.events.append((msg.time, level, text))

    def feed(self, msg):
        try:
            self._feed(msg)
        except Exception as e:
            self.parse_errors += 1
            self.events.append(
                (
                    msg.time,
                    "error",
                    "could not analyse message (%s: %s): %s"
                    % (type(e).__name__, e, msg.text[:120]),
                )
            )

    def _feed(self, msg):
        self.total += 1
        self.by_severity[msg.severity] += 1
        self.messages.append(msg)
        if self.first_time is None:
            self.first_time = msg.time
        self.last_time = msg.time
        text = msg.text.rstrip(".")

        if msg.severity <= 4 and not RE_BADLEN.match(text):
            self.event(msg, text, "error" if msg.severity <= 3 else "warn")

        m = RE_TX.match(text)
        if m:
            d = self.door(m.group("door"))
            data = _int_list(m.group("data"))
            if ": Msg to door" in text:
                # "<door>: Msg to door" is a seq sync packet to the door
                d.tx_sync += 1
            d.tx += 1
            d.last_tx_time = msg.time
            d.last_tx_seq = _seq(data)
            return

        if text.startswith("Msg to mastercontroller"):
            self.master_tx += 1
            return

        m = RE_RX.match(text)
        if m:
            addr = m.group("addr")
            self.last_rx_addr = addr
            data = _int_list(m.group("data"))
            if addr == MASTER_ADDRESS:
                self.master_rx += 1
                return
            d = self.door(self.addresses.get(addr, "Door " + addr), addr)
            d.rx += 1
            d.last_rx_time = msg.time
            latency = None
            if d.last_tx_time is not None:
                latency = (msg.time - d.last_tx_time) * 1000
            if len(data) == 16:
                if latency is not None:
                    d.latency_good.append(latency)
            else:
                d.rx_bad += 1
                if latency is not None:
                    d.latency_bad.append(latency)
            return

        m = RE_DECODED.match(text)
        if m:
            addr = self.last_rx_addr
            if addr is None or addr == MASTER_ADDRESS:
                return
            d = self.door(self.addresses.get(addr, "Door " + addr), addr)
            seq = _seq(_int_list(m.group("data")))
            d.decoded += 1
            if seq is not None and d.last_rx_seq is not None:
                gap = seq - d.last_rx_seq - 1
                if gap > 0:
                    d.lost += gap
                elif gap < 0:
                    d.seq_backwards += 1
                    self.event(
                        msg,
                        "%s: reply seq went backwards (%d -> %d)"
                        % (d.name, d.last_rx_seq, seq),
                        "warn",
                    )
            d.last_rx_seq = seq
            return

        m = RE_STATE.match(text)
        if m:
            d = self.door(m.group("door"))
            state = m.group("state").strip()
            d.voltage = float(m.group("v"))
            if d.state is not None and state != d.state:
                d.state_changes += 1
                self.event(msg, "%s: %s -> %s" % (d.name, d.state, state))
            d.state = state
            return

        m = RE_DESIRED.match(text)
        if m:
            d = self.door(m.group("door"))
            if d.desired is not None and d.desired != m.group("state"):
                self.event(
                    msg, "%s: desired %s -> %s" % (d.name, d.desired, m.group("state"))
                )
            d.desired = m.group("state")
            return

        if RE_BADLEN.match(text):
            return  # counted via the received frame length

        m = RE_SEQ_NOT_OK.match(text)
        if m:
            self.door(m.group("door")).seq_not_ok += 1
            self.event(msg, text, "warn")
            return

        m = RE_SYNC.match(text)
        if m:
            self.door(m.group("door")).sync_received += 1
            self.event(msg, text)
            return

        m = RE_MASTER_V.match(text)
        if m:
            self.master_voltage = float(m.group("v"))
            return

        if text.startswith("master: pressed_buttons = "):
            buttons = text.rsplit(" ", 1)[-1]
            if self.master_buttons is not None and buttons != self.master_buttons:
                self.event(
                    msg, "Panel buttons: %s -> %s" % (self.master_buttons, buttons)
                )
            self.master_buttons = buttons
            return

        if text.startswith("Refreshing display content"):
            self.display_refreshes += 1
            return

        m = RE_DISPLAY.match(text)
        if m and m.group("what") == "prep":
            self.display_times.append(float(m.group("t")))
            return

        if text.startswith("New DoorLogic input") or text.startswith("temp_unlock"):
            self.event(msg, text)

    def duration(self):
        if self.first_time is None:
            return 0.0
        return max(self.last_time - self.first_time, 0.0)


# --------------------------------------------------------------------------
# State files (sequence numbers, configs)


def key_hash(key):
    normalized = " ".join(key.split())
    return hashlib.sha256(normalized.encode()).hexdigest()[:12]


class FileInfo:
    def __init__(self, path, kind, mtime, details, error=None):
        self.path = path
        self.kind = kind
        self.mtime = mtime
        self.details = details
        self.error = error


def scan_files(root):
    """Collect *_rx_seq.log and lockd.cfg in root and its subdirectories."""
    patterns = [
        os.path.join(root, "*_rx_seq.log"),
        os.path.join(root, "*", "*_rx_seq.log"),
        os.path.join(root, "lockd.cfg"),
        os.path.join(root, "*", "lockd.cfg"),
    ]
    paths = []
    for p in patterns:
        try:
            paths.extend(glob.glob(p))
        except OSError:
            pass
    infos = []
    for path in sorted(set(paths)):
        try:
            mtime = os.path.getmtime(path)
            config = configparser.RawConfigParser()
            with open(path) as f:
                config.read_file(f)
        except (OSError, configparser.Error) as e:
            infos.append(FileInfo(path, "?", None, {}, str(e)))
            continue
        if path.endswith("_rx_seq.log"):
            details = {
                s: config.get(s, "rx_sequence", fallback="?") for s in config.sections()
            }
            infos.append(FileInfo(path, "seq", mtime, details))
        else:
            details = {}
            for s in config.sections():
                if config.get(s, "type", fallback="") != "door":
                    continue
                key = config.get(s, "key", fallback="")
                details[s] = {
                    "address": config.get(s, "address", fallback="?"),
                    "key": key_hash(key) if key else "-",
                    "seq_file": config.get(
                        s, "sequence_number_container_file", fallback="?"
                    ),
                }
            infos.append(FileInfo(path, "cfg", mtime, details))
    if not infos and not os.access(root, os.R_OK):
        infos.append(FileInfo(root, "?", None, {}, "not readable (run as root?)"))
    return infos


def addresses_from_config(path):
    config = configparser.RawConfigParser()
    try:
        with open(path) as f:
            config.read_file(f)
    except (OSError, configparser.Error):
        return None
    result = {}
    for s in config.sections():
        if config.get(s, "type", fallback="") == "door":
            result[config.get(s, "address")] = s
    return result or None


def query_status(timeout=0.5):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        sock.sendto(b"status", ("127.0.0.1", COMMAND_PORT))
        return json.loads(sock.recv(65535).decode())
    except (OSError, ValueError):
        return None
    finally:
        sock.close()


def parse_command_reply(data):
    """Normalise a reply to (ok, [(level, text), ...]).

    ok is None if the reply is not understood. Handles the JSON replies and
    the older plain "accepted"/"busy" ones.
    """
    text = data.decode(errors="replace").strip()
    try:
        reply = json.loads(text)
    except ValueError:
        reply = None
    if isinstance(reply, dict) and "ok" in reply:
        messages = [
            (m.get("level", "notice"), str(m.get("text", "")))
            for m in reply.get("messages", [])
            if isinstance(m, dict)
        ]
        return bool(reply["ok"]), messages
    if text == "accepted":
        return True, [("notice", "accepted")]
    if text == "busy":
        return False, [("error", "lockd is busy, try again in 2 seconds")]
    return None, [("warn", "unexpected reply: %s" % text[:200])]


def send_command(command, timeout=2.0, port=COMMAND_PORT):
    """Send one command to lockd and wait for its reply.

    Returns (ok, [(level, text), ...]); ok is None without a reply, which
    is normal for a lockd that predates command replies.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        sock.sendto(command.encode(), ("127.0.0.1", port))
        return parse_command_reply(sock.recv(65535))
    except socket.timeout:
        return None, [
            (
                "warn",
                "command sent, no reply within %g s (lockd down, or a version "
                "without command replies)" % timeout,
            )
        ]
    except OSError as e:
        return False, [("error", "cannot send to lockd: %s" % (e.strerror or e))]
    finally:
        sock.close()


# --------------------------------------------------------------------------
# Formatting helpers shared by report and TUI


def fmt_time(t):
    if t is None:
        return "-"
    return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")


def fmt_age(t, now=None):
    if t is None:
        return "-"
    s = int((now or time.time()) - t)
    if s < 0:
        return "future"
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if s >= size:
            return "%d%s ago" % (s // size, unit)
    return "%ds ago" % s


def fmt_ms(values):
    if not values:
        return "-"
    return "%d/%d/%d" % (min(values), statistics.median(values), max(values))


def door_rows(analyzer):
    """Rows for the overview table: (cells, level)."""
    header = (
        "Door",
        "Addr",
        "TX",
        "RX",
        "bad",
        "lost",
        "loss%",
        "lat ms good min/med/max",
        "lat bad",
        "state",
        "desired",
        "V",
    )
    rows = []
    for d in sorted(analyzer.doors.values(), key=lambda d: d.address):
        if d.silent:
            level = "error"
        elif d.rx_bad or d.lost or d.seq_not_ok:
            level = "warn"
        else:
            level = "ok"
        rows.append(
            (
                (
                    d.name,
                    d.address,
                    str(d.tx),
                    str(d.rx),
                    str(d.rx_bad),
                    str(d.lost),
                    "%.1f" % d.loss_percent(),
                    fmt_ms(d.latency_good),
                    fmt_ms(d.latency_bad),
                    "NO REPLIES" if d.silent else (d.state or "-"),
                    d.desired or "-",
                    "%.1f" % d.voltage if d.voltage is not None else "-",
                ),
                level,
            )
        )
    return header, rows


def findings(analyzer):
    """Plain-language conclusions: list of (level, text)."""
    out = []
    for d in analyzer.doors.values():
        if d.silent:
            out.append(
                (
                    "error",
                    "%s (%s): %d commands, no reply at all (no SYNCME either) -> "
                    "wrong key, no power/wiring or wrong address"
                    % (d.name, d.address, d.tx),
                )
            )
            continue
        if d.rx_bad:
            out.append(
                (
                    "warn",
                    "%s: %d of %d replies had a wrong length (merged frames, "
                    "median latency %s ms vs. %s ms for good ones) -> bus collisions"
                    % (
                        d.name,
                        d.rx_bad,
                        d.rx,
                        int(statistics.median(d.latency_bad)) if d.latency_bad else "-",
                        int(statistics.median(d.latency_good))
                        if d.latency_good
                        else "-",
                    ),
                )
            )
        if d.lost:
            out.append(
                (
                    "warn",
                    "%s: %d replies lost (%.1f %%, gaps in the door's sequence numbers)"
                    % (d.name, d.lost, d.loss_percent()),
                )
            )
        if d.tx and d.decoded and d.decoded < d.tx * 0.8:
            out.append(
                (
                    "warn",
                    "%s: only %d of %d commands answered with a valid reply"
                    % (d.name, d.decoded, d.tx),
                )
            )
        if d.seq_not_ok:
            out.append(
                (
                    "warn",
                    "%s: %d replies rejected as 'Seq not ok' (rx sequence file ahead of the door)"
                    % (d.name, d.seq_not_ok),
                )
            )
    if analyzer.master_tx and not analyzer.master_rx:
        out.append(("error", "Master controller does not answer"))
    if analyzer.master_voltage == 0.0:
        out.append(
            ("notice", "Master controller reports 0.0 V (ADC7 probably not connected)")
        )
    dur = analyzer.duration()
    if dur > 10 and analyzer.display_refreshes / dur > 0.3:
        out.append(
            (
                "notice",
                "Display redrawn %d times in %ds (blinking ATTENTION?)"
                % (analyzer.display_refreshes, dur),
            )
        )
    if not out and analyzer.total:
        out.append(("ok", "No problems found"))
    return out


def file_rows(infos):
    rows = []
    current_keys = {}
    # The lockd.cfg with the shortest path is the live one.
    cfgs = sorted((i for i in infos if i.kind == "cfg"), key=lambda i: len(i.path))
    if cfgs:
        current_keys = {s: v["key"] for s, v in cfgs[0].details.items()}
    for info in sorted(infos, key=lambda i: (i.mtime or 0)):
        if info.error:
            rows.append(((info.path, "", "", info.error), "error"))
            continue
        if info.kind == "seq":
            detail = ", ".join(
                "%s rx_sequence=%s" % (s, v) for s, v in info.details.items()
            )
            rows.append(
                ((info.path, fmt_time(info.mtime), fmt_age(info.mtime), detail), "ok")
            )
        else:
            parts = []
            level = "ok"
            for s, v in info.details.items():
                changed = s in current_keys and v["key"] != current_keys[s]
                if changed:
                    level = "warn"
                parts.append(
                    "%s addr=%s key#%s%s"
                    % (
                        s,
                        v["address"],
                        v["key"],
                        " (DIFFERS from live)" if changed else "",
                    )
                )
            rows.append(
                (
                    (
                        info.path,
                        fmt_time(info.mtime),
                        fmt_age(info.mtime),
                        "; ".join(parts),
                    ),
                    level,
                )
            )
    return ("File", "Modified", "Age", "Content"), rows


def report(analyzer, infos):
    lines = []
    dur = analyzer.duration()
    lines.append(
        "lockd log: %d messages over %.0f s (%s)"
        % (
            analyzer.total,
            dur,
            ", ".join(
                "%s %d" % (SEVERITY[k], v)
                for k, v in sorted(analyzer.by_severity.items())
            ),
        )
    )
    lines.append("")
    header, rows = door_rows(analyzer)
    table = [header] + [r[0] for r in rows]
    widths = [max(len(r[i]) for r in table) for i in range(len(header))]
    for r in table:
        lines.append("  ".join(c.ljust(w) for c, w in zip(r, widths)))
    lines.append("")
    lines.append(
        "Master: TX %d RX %d, voltage %s, buttons %s; display refreshes %d"
        % (
            analyzer.master_tx,
            analyzer.master_rx,
            analyzer.master_voltage,
            analyzer.master_buttons,
            analyzer.display_refreshes,
        )
    )
    lines.append("")
    lines.append("Findings:")
    for level, text in findings(analyzer):
        lines.append("  [%s] %s" % (level, text))
    events = list(analyzer.events)
    if events:
        lines.append("")
        lines.append("Events (last 30):")
        for t, level, text in events[-30:]:
            lines.append(
                "  %s [%s] %s"
                % (
                    datetime.datetime.fromtimestamp(t).strftime("%H:%M:%S.%f")[:-3],
                    level,
                    text,
                )
            )
    if infos:
        lines.append("")
        lines.append("Files:")
        _, rows = file_rows(infos)
        for cells, level in rows:
            lines.append("  [%s] %s" % (level, " | ".join(cells)))
    return "\n".join(lines)


# --------------------------------------------------------------------------
# TUI


TABS = ("Overview", "Events", "Files", "Log")


class Tui:
    def __init__(self, stdscr, analyzer, source, args, reader=None):
        self.reader = reader
        self.scr = stdscr
        self.analyzer = analyzer
        self.source = source
        self.args = args
        self.tab = 0
        self.scroll = 0
        self.paused = False
        self.filter = ""
        self.min_severity = 7
        self.infos = []
        self.infos_time = 0
        self.status = None
        self.status_time = 0
        self.command_result = None
        curses.curs_set(0)
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_GREEN, -1)
        curses.init_pair(2, curses.COLOR_YELLOW, -1)
        curses.init_pair(3, curses.COLOR_RED, -1)
        curses.init_pair(4, curses.COLOR_CYAN, -1)
        self.colors = {
            "ok": curses.color_pair(1),
            "notice": curses.color_pair(4),
            "warn": curses.color_pair(2),
            "error": curses.color_pair(3) | curses.A_BOLD,
        }
        self.scr.timeout(250)

    def put(self, y, x, text, attr=0):
        h, w = self.scr.getmaxyx()
        if y < 0 or y >= h or x >= w:
            return
        try:
            self.scr.addnstr(y, x, text, max(w - x - 1, 0), attr)
        except curses.error:
            pass

    def draw_table(self, y, header, rows):
        widths = [len(h) for h in header]
        for cells, _ in rows:
            for i, c in enumerate(cells):
                widths[i] = max(widths[i], len(c))
        self.put(
            y,
            1,
            "  ".join(h.ljust(w) for h, w in zip(header, widths)),
            curses.A_BOLD | curses.A_UNDERLINE,
        )
        for cells, level in rows:
            y += 1
            self.put(
                y,
                1,
                "  ".join(c.ljust(w) for c, w in zip(cells, widths)),
                self.colors.get(level, 0),
            )
        return y + 1

    def refresh_files(self):
        if time.time() - self.infos_time > 10:
            self.infos = scan_files(self.args.root)
            self.infos_time = time.time()

    def refresh_status(self):
        if self.args.status and time.time() - self.status_time > 2:
            self.status = query_status()
            self.status_time = time.time()

    def draw(self):
        self.scr.erase()
        h, w = self.scr.getmaxyx()
        a = self.analyzer
        title = " lockd-monitor | %s | %d msgs | %.0fs%s " % (
            self.source,
            a.total,
            a.duration(),
            " | PAUSED" if self.paused else "",
        )
        self.put(0, 0, title.ljust(w), curses.A_REVERSE)
        problem = None
        if self.reader is not None and self.reader.error:
            problem = "input stopped: " + self.reader.error
        elif self.reader is not None and self.reader.finished:
            problem = "end of input"
        if a.parse_errors:
            problem = (
                problem + " | " if problem else ""
            ) + "%d message(s) not analysed, see Events" % a.parse_errors
        if problem:
            self.put(
                0, len(title) + 1, problem, self.colors["error"] | curses.A_REVERSE
            )
        x = 1
        for i, name in enumerate(TABS):
            label = " %d %s " % (i + 1, name)
            self.put(1, x, label, curses.A_REVERSE if i == self.tab else curses.A_BOLD)
            x += len(label) + 1
        body_top = 3
        getattr(self, "draw_" + TABS[self.tab].lower())(body_top, h - 1 - body_top)
        help_ = " 1-4/Tab: view  arrows/PgUp/PgDn: scroll  /: filter  s: severity  p: pause  c: reset  x: command  q: quit "
        if self.filter:
            help_ += "| filter: %s " % self.filter
        self.put(h - 1, 0, help_.ljust(w), curses.A_REVERSE)
        self.scr.refresh()

    def draw_overview(self, y, height):
        a = self.analyzer
        header, rows = door_rows(a)
        y = self.draw_table(y, header, rows)
        self.put(
            y,
            1,
            "Master controller: TX %d RX %d  voltage %s  buttons %s  |  display refreshes %d, prep median %s s"
            % (
                a.master_tx,
                a.master_rx,
                a.master_voltage if a.master_voltage is not None else "-",
                a.master_buttons or "-",
                a.display_refreshes,
                "%.3f" % statistics.median(a.display_times) if a.display_times else "-",
            ),
        )
        if self.command_result is not None:
            t, command, ok, messages = self.command_result
            y += 2
            self.put(
                y,
                1,
                "Last command (%s): %s -> %s"
                % (
                    datetime.datetime.fromtimestamp(t).strftime("%H:%M:%S"),
                    command,
                    {True: "ok", False: "FAILED", None: "no reply"}[ok],
                ),
                curses.A_BOLD,
            )
            for level, text in messages:
                y += 1
                self.put(y, 3, text, self.colors.get(level, 0))
        y += 2
        self.put(y, 1, "Findings", curses.A_BOLD | curses.A_UNDERLINE)
        for level, text in findings(a):
            y += 1
            self.put(y, 3, text, self.colors.get(level, 0))
        if self.args.status:
            y += 2
            self.put(
                y,
                1,
                "lockd status (UDP %d)" % COMMAND_PORT,
                curses.A_BOLD | curses.A_UNDERLINE,
            )
            st = self.status
            if st is None:
                y += 1
                self.put(
                    y,
                    3,
                    "no answer (lockd down or too old for 'status')",
                    self.colors["warn"],
                )
            else:
                y += 1
                self.put(y, 3, "state: %s" % st.get("state"))
                for name, door in st.get("doors", {}).items():
                    y += 1
                    flags = [
                        k
                        for k in (
                            "locked",
                            "unlocked",
                            "closed",
                            "timedout",
                            "bad_key",
                            "wrong_rx_seq",
                        )
                        if door.get(k)
                    ]
                    level = (
                        "error"
                        if any(
                            f in flags for f in ("timedout", "bad_key", "wrong_rx_seq")
                        )
                        else "ok"
                    )
                    self.put(
                        y,
                        3,
                        "%s: %s" % (name, ", ".join(flags) or "-"),
                        self.colors[level],
                    )
                    for m in door.get("messages", []):
                        y += 1
                        self.put(
                            y, 5, m.get("text", ""), self.colors.get(m.get("level"), 0)
                        )

    def _scrolled(self, lines, height):
        total = len(lines)
        self.scroll = max(0, min(self.scroll, max(total - height, 0)))
        end = total - self.scroll
        return lines[max(end - height, 0) : end], total

    def draw_events(self, y, height):
        lines = [
            (
                level,
                "%s  %s"
                % (
                    datetime.datetime.fromtimestamp(t).strftime("%H:%M:%S.%f")[:-3],
                    text,
                ),
            )
            for t, level, text in self.analyzer.events
            if self.filter.lower() in text.lower()
        ]
        shown, total = self._scrolled(lines, height)
        if not lines:
            self.put(
                y, 1, "No events yet (state changes, warnings, commands, seq problems)."
            )
        for level, text in shown:
            self.put(y, 1, text, self.colors.get(level, 0))
            y += 1

    def draw_files(self, y, height):
        self.put(
            y,
            1,
            "Sequence files and configs in %s (+ subdirectories). The seq file is rewritten"
            % self.args.root,
        )
        self.put(
            y + 1,
            1,
            "every 32768 valid replies (~3 h), so its mtime shows roughly the last contact with that door.",
        )
        header, rows = file_rows(self.infos)
        if not rows:
            self.put(y + 3, 1, "No files found.", self.colors["warn"])
            return
        self.draw_table(y + 3, header, rows)

    def draw_log(self, y, height):
        level_attr = {3: "error", 4: "warn", 5: "notice", 6: "ok"}
        lines = [
            (
                level_attr.get(m.severity, ""),
                "%s %-5s %s"
                % (
                    datetime.datetime.fromtimestamp(m.time).strftime("%H:%M:%S.%f")[
                        :-3
                    ],
                    SEVERITY[m.severity],
                    m.text,
                ),
            )
            for m in self.analyzer.messages
            if m.severity <= self.min_severity and self.filter.lower() in m.text.lower()
        ]
        shown, total = self._scrolled(lines, height)
        for level, text in shown:
            self.put(y, 1, text, self.colors.get(level, 0))
            y += 1

    def prompt(self, label):
        h, w = self.scr.getmaxyx()
        curses.echo()
        curses.curs_set(1)
        self.put(h - 1, 0, (" " + label).ljust(w), curses.A_REVERSE)
        self.scr.timeout(-1)
        try:
            value = self.scr.getstr(h - 1, len(label) + 1, 60).decode()
        finally:
            curses.noecho()
            curses.curs_set(0)
            self.scr.timeout(250)
        return value

    def command_menu(self):
        """Pick a command, confirm it and send it to lockd."""
        h, w = self.scr.getmaxyx()
        keys = "123456789"
        width = min(w - 2, 64)
        top = max(1, (h - len(COMMANDS) - 6) // 2)
        lines = ["Send a command to lockd (UDP %d)" % COMMAND_PORT, ""]
        lines += ["%s  %-16s %s" % (k, c, d) for k, (c, d) in zip(keys, COMMANDS)]
        lines += ["", "other key: cancel"]
        for i, text in enumerate(lines):
            self.put(top + i, 2, (" " + text).ljust(width), curses.A_REVERSE)
        self.scr.timeout(-1)
        try:
            key = self.scr.getch()
            if key == -1 or chr(key) not in keys[: len(COMMANDS)]:
                return
            command = COMMANDS[keys.index(chr(key))][0]
            self.put(
                top + len(lines) - 1,
                2,
                (" send '%s'? y/N" % command).ljust(width),
                self.colors["warn"] | curses.A_REVERSE | curses.A_BOLD,
            )
            self.scr.refresh()
            if self.scr.getch() not in (ord("y"), ord("Y")):
                return
        finally:
            self.scr.timeout(250)
            self.scr.clear()  # repaint everything under the menu
        ok, messages = send_command(command)
        now = time.time()
        self.command_result = (now, command, ok, messages)
        level = {True: "ok", False: "error", None: "warn"}[ok]
        self.analyzer.events.append((now, level, "command sent: %s" % command))
        for lvl, text in messages:
            self.analyzer.events.append((now, lvl, "  " + text))
        self.status_time = 0  # refresh the status view right away

    def handle_key(self, key):
        h, _ = self.scr.getmaxyx()
        if key in (ord("q"), 27):
            return False
        if ord("1") <= key <= ord(str(len(TABS))):
            self.tab, self.scroll = key - ord("1"), 0
        elif key == 9:
            self.tab, self.scroll = (self.tab + 1) % len(TABS), 0
        elif key == curses.KEY_BTAB:
            self.tab, self.scroll = (self.tab - 1) % len(TABS), 0
        elif key == curses.KEY_UP:
            self.scroll += 1
        elif key == curses.KEY_DOWN:
            self.scroll = max(0, self.scroll - 1)
        elif key == curses.KEY_PPAGE:
            self.scroll += h - 5
        elif key == curses.KEY_NPAGE:
            self.scroll = max(0, self.scroll - (h - 5))
        elif key == curses.KEY_END:
            self.scroll = 0
        elif key == ord("p"):
            self.paused = not self.paused
        elif key == ord("/"):
            self.filter = self.prompt("filter (empty = none): ")
            self.scroll = 0
        elif key == ord("s"):
            # cycle DEBUG -> INFO -> WARN -> ERROR
            order = [7, 6, 4, 3]
            self.min_severity = (
                order[(order.index(self.min_severity) + 1) % len(order)]
                if self.min_severity in order
                else 7
            )
        elif key == ord("c"):
            addresses = self.analyzer.addresses
            self.analyzer.__init__(addresses)
        elif key == ord("r"):
            self.infos_time = 0
        elif key == ord("x"):
            self.command_menu()
        return True

    def run(self, incoming):
        while True:
            if not self.paused:
                for _ in range(2000):
                    try:
                        self.analyzer.feed(incoming.get_nowait())
                    except queue.Empty:
                        break
            self.refresh_files()
            self.refresh_status()
            self.draw()
            key = self.scr.getch()
            if key != -1 and not self.handle_key(key):
                return


# --------------------------------------------------------------------------


def main(argv=None):
    """Entry point: no tracebacks for Ctrl-C, broken pipes or crashes."""
    try:
        return _main(argv)
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        # e.g. `--report | head`: silence the error on interpreter exit
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except OSError:
            pass
        return 0
    except Exception as e:
        import tempfile
        import traceback

        path = os.path.join(tempfile.gettempdir(), "lockd-monitor-crash.log")
        try:
            with open(path, "a") as f:
                f.write("--- %s\n" % fmt_time(time.time()))
                traceback.print_exc(file=f)
            where = "details in %s" % path
        except OSError:
            where = "no crash log written"
        sys.stderr.write(
            "lockd-monitor: unexpected error: %s: %s (%s)\n"
            % (type(e).__name__, e, where)
        )
        return 1


def _main(argv=None):
    parser = argparse.ArgumentParser(
        prog="lockd-monitor",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    src = parser.add_mutually_exclusive_group()
    src.add_argument(
        "--listen", action="store_true", help="receive syslog on UDP (default)"
    )
    src.add_argument("--file", help="read a capture file (tcpdump -A or plain lines)")
    src.add_argument("--stdin", action="store_true", help="read a capture from stdin")
    parser.add_argument(
        "--port",
        type=int,
        default=SYSLOG_PORT,
        help="syslog UDP port (default %(default)s)",
    )
    parser.add_argument(
        "--root",
        default="/root",
        help="directory with lockd.cfg and *_rx_seq.log (default %(default)s)",
    )
    parser.add_argument(
        "--config", help="lockd.cfg for door addresses (default: ROOT/lockd.cfg)"
    )
    parser.add_argument(
        "--date", help="date of a capture file, YYYY-MM-DD (tcpdump only has the time)"
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="poll lockd's UDP 'status' query (needs a lockd that supports it)",
    )
    parser.add_argument(
        "--report", action="store_true", help="print a text report instead of the TUI"
    )
    parser.add_argument(
        "--command",
        choices=[c for c, _ in COMMANDS],
        help="send one command to lockd, print the reply and exit "
        "(exit code 0 ok, 1 failed, 3 no reply)",
    )
    args = parser.parse_args(argv)

    if args.command:
        ok, messages = send_command(args.command)
        for level, text in messages:
            print("%s: %s" % (level.capitalize(), text))
        return {True: 0, False: 1, None: 3}[ok]

    reader = None
    addresses = addresses_from_config(
        args.config or os.path.join(args.root, "lockd.cfg")
    )
    analyzer = Analyzer(addresses)
    incoming = queue.Queue()

    if args.file:
        base = datetime.date.fromisoformat(args.date) if args.date else None
        try:
            with open(args.file, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError as e:
            parser.exit(
                1, "lockd-monitor: cannot read %s: %s\n" % (args.file, e.strerror or e)
            )
        for msg in parse_capture(text, base):
            incoming.put(msg)
        source = os.path.basename(args.file)
    elif args.stdin:
        source = "stdin"
        if args.report:
            base = datetime.date.fromisoformat(args.date) if args.date else None
            for msg in parse_capture(sys.stdin.read(), base):
                incoming.put(msg)
        else:
            # Keep reading the pipe on a duplicate fd; fd 0 becomes the
            # terminal for curses.
            pipe = os.fdopen(os.dup(0), encoding="utf-8", errors="replace")
            try:
                tty = open("/dev/tty")
            except OSError:
                parser.exit(
                    1, "--stdin needs a terminal for the TUI (or use --report)\n"
                )
            os.dup2(tty.fileno(), 0)
            sys.stdin = tty
            reader = StreamCaptureReader(pipe, incoming)
            reader.start()
    else:
        if args.report:
            parser.error("--report needs --file or --stdin")
        try:
            reader = SyslogListener("127.0.0.1", args.port, incoming)
            reader.start()
        except OSError as e:
            parser.exit(
                1,
                "cannot listen on UDP 127.0.0.1:%d: %s\n(is another monitor/socat/nc running?)\n"
                % (args.port, e),
            )
        source = "udp:%d" % args.port

    if args.report:
        while True:
            try:
                analyzer.feed(incoming.get_nowait())
            except queue.Empty:
                break
        print(report(analyzer, scan_files(args.root)))
        return 0

    try:
        curses.wrapper(
            lambda scr: Tui(scr, analyzer, source, args, reader).run(incoming)
        )
    except KeyboardInterrupt:
        pass  # Ctrl-C quits like "q"
    return 0


if __name__ == "__main__":
    sys.exit(main())
