import unittest

import mock

from . import doorlogic

DoorLogic = doorlogic.DoorLogic


def make_door(name, locked=True, messages=None):
    door = mock.MagicMock()
    door.name = name
    door.is_locked.return_value = locked
    door.get_messages.return_value = messages or []
    return door


class NetworkCommandTest(unittest.TestCase):
    def setUp(self):
        self.logic = DoorLogic()
        self.front = make_door("Front Door")
        self.back = make_door("Back Door")
        self.logic.add_door(self.front)
        self.logic.add_door(self.back)

    def command(self, value):
        return self.logic.policy(
            "udp", DoorLogic.Origin.NETWORK, "", DoorLogic.Input.COMMAND, value
        )

    def texts(self, result, level):
        return [m["text"] for m in result["messages"] if m["level"] == level]

    def test_unlock_back_door(self):
        result = self.command("unlock")
        self.assertTrue(result["ok"])
        self.assertIn(
            "Unlocking Back Door for 5 seconds.", self.texts(result, "notice")
        )
        self.back.unlock.assert_called_once()

    def test_unlock_reports_door_errors(self):
        error = {"level": "error", "text": "Back Door: no answer"}
        self.back.get_messages.return_value = [error]
        result = self.command("unlock")
        self.assertFalse(result["ok"])
        self.assertIn(error, result["messages"])
        # The command is still sent, the door might answer again.
        self.back.unlock.assert_called_once()

    def test_unknown_command(self):
        result = self.command("rm -rf")
        self.assertFalse(result["ok"])
        self.assertEqual(self.texts(result, "error"), ["Unknown command 'rm -rf'."])

    def test_missing_door(self):
        del self.logic.doors["Back Door"]
        result = self.command("unlock")
        self.assertFalse(result["ok"])
        self.assertEqual(self.texts(result, "error"), ["Back Door is not configured."])

    def test_state_already_set(self):
        self.command("member")
        result = self.command("member")
        self.assertTrue(result["ok"])
        self.assertIn("State is already MEMBER.", self.texts(result, "notice"))

    def test_lock_includes_messages_of_all_doors(self):
        notice = {"level": "notice", "text": "Front Door: door is open"}
        self.front.get_messages.return_value = [notice]
        result = self.command("lock")
        self.assertTrue(result["ok"])
        self.assertIn(notice, result["messages"])
        self.assertEqual(self.logic.state, DoorLogic.State.DOWN)

    def test_bell_code_rejected_when_closed(self):
        self.command("closed")
        result = self.command("bell_code_front")
        self.assertFalse(result["ok"])
        self.assertIn("state is CLOSED", self.texts(result, "error")[0])
        self.front.unlock.assert_not_called()

    def test_bell_code_door_already_unlocked(self):
        self.command("member")
        self.front.is_locked.return_value = False
        result = self.command("bell_code_front")
        self.assertTrue(result["ok"])
        self.assertIn("Front Door is already unlocked.", self.texts(result, "notice"))


if __name__ == "__main__":
    unittest.main()
