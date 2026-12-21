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

    def test_command_is_queued_and_answered_via_reply(self):
        self.command.handle(b"unlock\n", self.addr, now=100)
        input = self.input_queue.get_nowait()
        self.assertEqual(input["input_value"], "unlock")

        result = {"ok": True, "messages": [{"level": "notice", "text": "x"}]}
        input["reply"](result)
        self.assertEqual(json.loads(self.reply()), result)

    def test_command_within_interval_is_busy(self):
        self.command.handle(b"unlock", self.addr, now=100)
        self.input_queue.get_nowait()

        self.command.handle(b"lock", self.addr, now=100 + COMMAND_INTERVAL - 0.1)
        reply = json.loads(self.reply())
        self.assertFalse(reply["ok"])
        self.assertIn("busy", reply["messages"][0]["text"])
        self.assertEqual(reply["messages"][0]["level"], "error")
        self.assertTrue(self.input_queue.empty())

    def test_command_after_interval_is_queued(self):
        self.command.handle(b"unlock", self.addr, now=100)
        self.command.handle(b"lock", self.addr, now=100 + COMMAND_INTERVAL)
        self.assertEqual(self.input_queue.qsize(), 2)

    def test_status_is_not_rate_limited(self):
        self.command.handle(b"unlock", self.addr, now=100)
        self.command.handle(b"status", self.addr, now=100.1)
        self.assertEqual(json.loads(self.reply()), self.status)
        self.assertEqual(self.input_queue.qsize(), 1)

    def test_status_without_provider(self):
        self.command.status_provider = None
        self.command.handle(b"status", self.addr)
        self.assertEqual(json.loads(self.reply()), {})


if __name__ == "__main__":
    unittest.main()
