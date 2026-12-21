import unittest
from unittest import mock

from PIL import Image

from . import display_controller, displaylogic, doorlogic


class FakeDisplay:
    def __init__(self):
        self._image = Image.new("RGB", (98, 70))
        self.frames = 0
        self.reinits = 0

    def __getattr__(self, name):
        return getattr(self._image, name)

    def update(self):
        self.frames += 1

    def reinit(self):
        self.reinits += 1


class FakeDoor:
    def __init__(self, name, timedout=False):
        self.name = name
        self.timedout = timedout

    def add_state_listener(self, listener):
        pass

    def is_closed(self):
        return True

    def is_locked(self):
        return True

    def is_timedout(self):
        return self.timedout

    def is_bad_key(self):
        return False

    def is_wrong_rx_seq(self):
        return False


class DisplayRedrawTest(unittest.TestCase):
    def run_for(self, seconds, back_door_timedout):
        clock = [1000.0]
        with mock.patch("time.time", lambda: clock[0]):
            disp = FakeDisplay()
            ctrl = display_controller.DisplayController(disp, 0.5)
            logic = displaylogic.DisplayLogic(ctrl)
            logic.add_door(FakeDoor("Front Door"))
            logic.add_door(FakeDoor("Back Door", back_door_timedout))
            state = doorlogic.DoorLogic()
            state.state = state.State.MEMBER
            logic.update_state(state)
            for _ in range(int(seconds * 10)):
                clock[0] += 0.1
                logic.tick()
                ctrl.tick()
        return disp

    def test_no_redraw_without_changes(self):
        # Boot screen + first state screen, then nothing.
        self.assertEqual(self.run_for(120, back_door_timedout=False).frames, 2)

    def test_attention_blink_redraws_only_on_toggle(self):
        frames = self.run_for(120, back_door_timedout=True).frames
        # ATTENTION toggles every 4 s -> ~30 frames, not one every 2 s
        self.assertLessEqual(frames, 32)
        self.assertGreaterEqual(frames, 28)

    def test_reinit_forces_redraw_of_unchanged_content(self):
        clock = [1000.0]
        with mock.patch("time.time", lambda: clock[0]):
            disp = FakeDisplay()
            ctrl = display_controller.DisplayController(disp, 0.5)
            self.assertEqual(disp.frames, 1)
            clock[0] += display_controller.REINIT_INTERVAL + 1
            ctrl.tick()
            clock[0] += 3
            ctrl.tick()
        self.assertEqual(disp.reinits, 1)
        self.assertEqual(disp.frames, 2)


if __name__ == "__main__":
    unittest.main()
