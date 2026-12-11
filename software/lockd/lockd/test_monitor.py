import io
import os
import tempfile
import unittest
from unittest import mock

from . import monitor

CAPTURE = """\
13:34:46.243587 IP localhost.43019 > localhost.23514: UDP, length 91
E..w.9@.@..:..........[..c.v<159>Front Door Msg to door: [13, 181, 125, 59, 68, 2, 0, 0, 0, 0, 83, 69, 83, 65, 77, 69].
13:34:46.244533 IP localhost.43019 > localhost.23514: UDP, length 87
E..s.:@.@..=..........[.._.r<159>Back Door Msg to door: [122, 15, 0, 0, 68, 2, 0, 0, 0, 0, 83, 69, 83, 65, 77, 69].
13:34:46.262567 IP localhost.43019 > localhost.23514: UDP, length 109
E....>@.@..#..........[..u..<159>Received data from address b'A' :[35, 219, 16, 193, 93, 143, 53, 18, 17, 163, 238, 128, 50, 21, 1, 158].
13:34:46.263649 IP localhost.43019 > localhost.23514: UDP, length 84
E..p.?@.@..;..........[..\\.o<159>Decoded message: [44, 249, 12, 3, 83, 0, 3, 0, 132, 0, 83, 69, 83, 65, 77, 69].
13:34:46.264738 IP localhost.43019 > localhost.23514: UDP, length 58
E..V.A@.@..S..........[..B.U<158>Front Door: Door state: CLOSED LOCKED Voltage=13.2 V.
13:34:46.684244 IP localhost.43019 > localhost.23514: UDP, length 91
E..w.|@.@.............[..c.v<159>Front Door Msg to door: [14, 181, 125, 59, 68, 2, 0, 0, 0, 0, 83, 69, 83, 65, 77, 69].
13:34:46.730244 IP localhost.43019 > localhost.23514: UDP, length 186
E.....@.@.............[.....<159>Received data from address b'A' :[35, 219, 16, 193, 93, 143, 53, 18, 17, 163, 238, 128, 50, 21, 1, 158, 168, 22, 14, 129, 212, 181, 159, 194, 241, 232, 159, 248, 89, 230, 125, 122].
13:34:46.730946 IP localhost.43019 > localhost.23514: UDP, length 59
E..W..@.@.............[..C.V<156>Front Door: The received message is not 16 bytes long.
13:34:47.477718 IP localhost.43019 > localhost.23514: UDP, length 112
E.....@.@.............[..x..<159>Received data from address b'A' :[93, 123, 85, 93, 12, 231, 113, 79, 79, 107, 212, 164, 156, 32, 167, 104].
13:34:47.479009 IP localhost.43019 > localhost.23514: UDP, length 84
E..p..@.@.............[..\\.o<159>Decoded message: [47, 249, 12, 3, 83, 0, 3, 0, 132, 0, 83, 69, 83, 65, 77, 69].
13:34:47.480135 IP localhost.43019 > localhost.23514: UDP, length 58
E..V..@.@.............[..B.U<158>Front Door: Door state: UNLOCKED Voltage=13.2 V.
"""


class MonitorTest(unittest.TestCase):
    def analyze(self, text):
        analyzer = monitor.Analyzer()
        for msg in monitor.parse_capture(text):
            analyzer.feed(msg)
        return analyzer

    def test_parse_tcpdump(self):
        messages = monitor.parse_capture(CAPTURE)
        self.assertEqual(len(messages), 11)
        self.assertEqual(messages[0].severity, 7)
        self.assertTrue(messages[0].text.startswith("Front Door Msg to door"))
        self.assertEqual(messages[7].severity, 4)

    def test_parse_plain_lines(self):
        messages = monitor.parse_capture(
            "<158>Master state: Voltage=0.0 V.\x00<156>x\x00"
        )
        self.assertEqual([m.severity for m in messages], [6, 4])

    def test_door_statistics(self):
        a = self.analyze(CAPTURE)
        front, back = a.doors["Front Door"], a.doors["Back Door"]
        self.assertEqual(
            (front.tx, front.rx, front.rx_bad, front.decoded), (2, 3, 1, 2)
        )
        # door seq 0x030cf92c -> 0x030cf92f: two replies lost
        self.assertEqual(front.lost, 2)
        self.assertEqual(front.state, "UNLOCKED")
        self.assertEqual(front.voltage, 13.2)
        self.assertTrue(back.silent is False)  # only 1 command, not yet "silent"
        self.assertEqual(back.tx, 1)
        self.assertTrue(any("CLOSED LOCKED -> UNLOCKED" in e[2] for e in a.events))

    def test_silent_door_finding(self):
        a = monitor.Analyzer()
        for _ in range(5):
            a.feed(monitor.LogMessage(0, 7, "Back Door Msg to door: [1, 0, 0, 0]."))
        self.assertTrue(a.doors["Back Door"].silent)
        self.assertTrue(any(level == "error" for level, _ in monitor.findings(a)))

    def test_scan_files_never_shows_keys(self):
        with tempfile.TemporaryDirectory() as root:
            os.mkdir(os.path.join(root, "backup"))
            for path, key in (
                ("lockd.cfg", "11 22 33"),
                ("backup/lockd.cfg", "44 55 66"),
            ):
                with open(os.path.join(root, path), "w") as f:
                    f.write("[Back Door]\ntype = door\naddress = B\nkey = %s\n" % key)
            with open(os.path.join(root, "back_door_rx_seq.log"), "w") as f:
                f.write("[Back Door]\nrx_sequence = 42\n")
            infos = monitor.scan_files(root)
            text = monitor.report(monitor.Analyzer(), infos)
            self.assertNotIn("11 22 33", text)
            self.assertNotIn("44 55 66", text)
            self.assertIn("rx_sequence=42", text)
            self.assertIn("DIFFERS from live", text)

    def test_bad_message_does_not_crash(self):
        a = monitor.Analyzer()
        broken = mock.Mock()
        broken.match.side_effect = ValueError("boom")
        with mock.patch.object(monitor, "RE_TX", broken):
            a.feed(monitor.LogMessage(0, 7, "Front Door Msg to door: [1]"))
        self.assertEqual(a.parse_errors, 1)
        self.assertIn("boom", a.events[-1][2])

    def test_main_ctrl_c(self):
        with mock.patch.object(monitor, "_main", side_effect=KeyboardInterrupt):
            self.assertEqual(monitor.main([]), 130)

    def test_main_unexpected_error_writes_crash_log(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch("tempfile.gettempdir", return_value=tmp),
            mock.patch.object(monitor, "_main", side_effect=RuntimeError("kaputt")),
            mock.patch("sys.stderr", new_callable=io.StringIO) as err,
        ):
            self.assertEqual(monitor.main([]), 1)
            self.assertIn("unexpected error: RuntimeError: kaputt", err.getvalue())
            with open(os.path.join(tmp, "lockd-monitor-crash.log")) as f:
                self.assertIn("Traceback", f.read())

    def test_source_thread_records_error(self):
        class Broken(monitor.SourceThread):
            def receive(self):
                raise OSError("socket gone")

        t = Broken()
        t.start()
        t.join(1)
        self.assertTrue(t.finished)
        self.assertEqual(t.error, "OSError: socket gone")


if __name__ == "__main__":
    unittest.main()


class CommandTest(unittest.TestCase):
    def test_parse_json_reply(self):
        ok, messages = monitor.parse_command_reply(
            b'{"ok": false, "messages": [{"level": "error", "text": "no answer"}]}'
        )
        self.assertFalse(ok)
        self.assertEqual(messages, [("error", "no answer")])

    def test_parse_old_replies(self):
        self.assertTrue(monitor.parse_command_reply(b"accepted")[0])
        self.assertFalse(monitor.parse_command_reply(b"busy")[0])
        self.assertIsNone(monitor.parse_command_reply(b"???")[0])

    def _server(self, reply):
        import socket
        import threading

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        received = []

        def serve():
            data, addr = sock.recvfrom(100)
            received.append(data)
            if reply is not None:
                sock.sendto(reply, addr)
            sock.close()

        t = threading.Thread(target=serve, daemon=True)
        t.start()
        return sock.getsockname()[1], received, t

    def test_send_command(self):
        port, received, t = self._server(b'{"ok": true, "messages": []}')
        self.assertEqual(monitor.send_command("lock", port=port), (True, []))
        t.join(1)
        self.assertEqual(received, [b"lock"])

    def test_send_command_without_reply(self):
        port, received, t = self._server(None)
        ok, messages = monitor.send_command("unlock", timeout=0.2, port=port)
        self.assertIsNone(ok)
        self.assertEqual(messages[0][0], "warn")

    def test_main_command(self):
        with (
            mock.patch.object(
                monitor, "send_command", return_value=(False, [("error", "busy")])
            ) as send,
            mock.patch("sys.stdout", new_callable=io.StringIO) as out,
        ):
            self.assertEqual(monitor.main(["--command", "public"]), 1)
        send.assert_called_once_with("public")
        self.assertIn("Error: busy", out.getvalue())
