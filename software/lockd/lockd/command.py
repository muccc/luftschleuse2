#    This file is part of lockd, the daemon of the luftschleuse2 project.
#
#    See https://github.com/muccc/luftschleuse2 for more information.
#
#    Copyright (C) 2013 Tobias Schneider <schneider@muc.ccc.de>
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU General Public License for more details.
#
#    You should have received a copy of the GNU General Public License
#    along with this program.  If not, see <http://www.gnu.org/licenses/>.
import json
import logging
import socket
import threading
import time

from .doorlogic import DoorLogic

# We do not allow more than one command every two seconds.
COMMAND_INTERVAL = 2


class UDPCommand(threading.Thread):
    """Receive commands via UDP and answer the sender.

    Every request gets one JSON datagram as reply:
      - commands: {"ok": bool, "messages": [{"level", "text"}]}, where
        level is "error" or "notice". The reply is sent by the main loop
        after DoorLogic handled the command, see
        DoorLogic._network_command(). Commands dropped by the rate limit
        are answered here with ok = false.
      - "status": the system and door state, see Lockd.get_status().
        Status queries are not rate limited.

    Senders that do not wait for a reply (e.g. `nc -w 0`) keep working.
    """

    def __init__(self, host, port, input_queue, status_provider=None):
        # TODO: rewrite to use TCP
        threading.Thread.__init__(self)
        self.logger = logging.getLogger("logger")
        self.port = port
        self.host = host
        self.input_queue = input_queue
        self.status_provider = status_provider
        self.last_command_time = None

        self.sock = socket.socket(
            socket.AF_INET,  # Internet
            socket.SOCK_DGRAM,
        )  # UDP
        self.sock.bind((host, port))
        self.daemon = True
        self.start()

    def _reply(self, addr, message):
        try:
            self.sock.sendto(message.encode("utf-8"), addr)
        except OSError as e:
            self.logger.debug("Could not reply to %s: %s" % (addr, e))

    def _reply_json(self, addr, data):
        self._reply(addr, json.dumps(data))

    def handle(self, data, addr, now=None):
        if now is None:
            now = time.time()
        command = data.decode("utf-8", errors="replace").strip()

        if command == "status":
            status = self.status_provider() if self.status_provider else {}
            self._reply_json(addr, status)
            return

        if (
            self.last_command_time is not None
            and now - self.last_command_time < COMMAND_INTERVAL
        ):
            self.logger.info("Dropping command %r: rate limited" % command)
            self._reply_json(
                addr,
                {
                    "ok": False,
                    "messages": [
                        {
                            "level": "error",
                            "text": "lockd is busy (another command was just "
                            "sent). Try again in a few seconds.",
                        }
                    ],
                },
            )
            return

        self.last_command_time = now
        self.input_queue.put(
            {
                "origin_name": "udp",
                "origin_type": DoorLogic.Origin.NETWORK,
                "input_name": "",
                "input_type": DoorLogic.Input.COMMAND,
                "input_value": command,
                # Called by the main loop with the result of the command.
                "reply": lambda result: self._reply_json(addr, result),
            }
        )

    def run(self):
        while True:
            data, addr = self.sock.recvfrom(1024)  # buffer size is 1024 bytes
            print("received message:", data)
            self.handle(data, addr)
