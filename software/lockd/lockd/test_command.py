import json
import queue
import socket
import unittest

from .command import UDPCommand, COMMAND_INTERVAL


class UDPCommandTest(unittest.TestCase):
    def setUp(self):
        self.input_queue = queue.Queue()
        self.status = {"state": "member", "doors": {}}
        # Port 0: let the OS pick a free port, the thread is not used here.
        self.command = UDPCommand(
            "127.0.0.1", 0, self.input_queue, status_provider=lambda: self.status
        )
        self.client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.client.bind(("127.0.0.1", 0))
        self.client.settimeout(1)
        self.addr = self.client.getsockname()

    def tearDown(self):
        self.client.close()

    def reply(self):
        return self.client.recv(1024).decode("utf-8")

    def test_command_is_queued_and_accepted(self):
        self.command.handle(b"unlock\n", self.addr, now=100)
        self.assertEqual(self.reply(), "accepted")
        self.assertEqual(self.input_queue.get_nowait()["input_value"], "unlock")

    def test_command_within_interval_is_busy(self):
        self.command.handle(b"unlock", self.addr, now=100)
        self.reply()
        self.input_queue.get_nowait()

        self.command.handle(b"lock", self.addr, now=100 + COMMAND_INTERVAL - 0.1)
        self.assertEqual(self.reply(), "busy")
        self.assertTrue(self.input_queue.empty())

    def test_command_after_interval_is_accepted(self):
        self.command.handle(b"unlock", self.addr, now=100)
        self.reply()
        self.command.handle(b"lock", self.addr, now=100 + COMMAND_INTERVAL)
        self.assertEqual(self.reply(), "accepted")

    def test_status_is_not_rate_limited(self):
        self.command.handle(b"unlock", self.addr, now=100)
        self.reply()
        self.command.handle(b"status", self.addr, now=100.1)
        self.assertEqual(json.loads(self.reply()), self.status)
        self.assertEqual(self.input_queue.qsize(), 1)

    def test_status_without_provider(self):
        self.command.status_provider = None
        self.command.handle(b"status", self.addr)
        self.assertEqual(json.loads(self.reply()), {})


if __name__ == "__main__":
    unittest.main()
