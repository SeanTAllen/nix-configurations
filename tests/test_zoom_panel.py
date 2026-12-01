import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / "modules" / "zoom-panel" / "zoom_panel_state.py"
spec = importlib.util.spec_from_file_location("zoom_panel_state", path)
state = importlib.util.module_from_spec(spec)
spec.loader.exec_module(state)
PanelCycle = state.PanelCycle


class PanelCycleTest(unittest.TestCase):
    def test_open_and_close_in_either_signal_order(self):
        for open_first in ((4943, 1250), (3840, 2353)):
            for close_first in ((2738, 2353), (3840, 1250)):
                with self.subTest(open_first=open_first, close_first=close_first):
                    cycle = PanelCycle(3840, 2160, 1250)
                    samples = [
                        (0.0, *open_first, False),
                        (0.2, 4943, 2353, True),
                        (2.0, 4943, 2353, False),
                        (2.1, 3840, 2353, False),
                        (3.0, *close_first, False),
                        (3.2, 2738, 1250, True),
                        (5.0, 2738, 1250, False),
                        (5.1, 3840, 1250, False),
                        (6.0, 4943, 2353, True),
                    ]
                    for now, width, minimum, restore in samples:
                        self.assertEqual(cycle.observe(width, 2160, minimum, now),
                                         restore, f"t={now}, width={width}, minimum={minimum}")

    def test_width_rounding_at_open_and_close(self):
        for closing in (False, True):
            for offset in (-3, -2, 0, 2, 3):
                with self.subTest(closing=closing, offset=offset):
                    cycle = PanelCycle(3840, 2160, 1250)
                    if closing:
                        self.assertTrue(cycle.observe(4943, 2160, 2353, 0))
                        self.assertFalse(cycle.observe(3840, 2160, 2353, 1))
                    width = (2737 if closing else 4943) + offset
                    minimum = 1250 if closing else 2353
                    self.assertEqual(cycle.observe(width, 2160, minimum, 2),
                                     abs(offset) <= 2)
                    if abs(offset) <= 2:
                        self.assertFalse(cycle.observe(width, 2160, minimum, 3))
                        self.assertFalse(cycle.observe(3840, 2160, minimum, 4))
                        following = (4943, 2353) if closing else (2738, 1250)
                        self.assertTrue(cycle.observe(following[0], 2160, following[1], 5))

    def test_restoration_and_next_hint_can_arrive_together(self):
        cycle = PanelCycle(3840, 2160, 1250)
        self.assertTrue(cycle.observe(4943, 2160, 2353, 0))
        self.assertFalse(cycle.observe(3840, 2160, 1250, 2))
        self.assertTrue(cycle.observe(2738, 2160, 1250, 2.1))
        self.assertFalse(cycle.observe(3840, 2160, 2353, 4))
        self.assertTrue(cycle.observe(4943, 2160, 2353, 4.1))

    def test_repeated_samples_do_not_extend_the_pairing_deadline(self):
        for closing in (False, True):
            for geometry_first in (False, True):
                for delay in (1.0, 1.01):
                    with self.subTest(closing=closing, geometry_first=geometry_first, delay=delay):
                        cycle = PanelCycle(3840, 2160, 1250)
                        if closing:
                            self.assertTrue(cycle.observe(4943, 2160, 2353, 0))
                            self.assertFalse(cycle.observe(3840, 2160, 2353, 1))
                        width = 2738 if closing else 4943
                        previous, current = (2353, 1250) if closing else (1250, 2353)
                        first = (width, previous) if geometry_first else (3840, current)
                        for now in (2, 2.75):
                            self.assertFalse(cycle.observe(first[0], 2160, first[1], now))
                        self.assertEqual(cycle.observe(width, 2160, current, 2 + delay),
                                         delay <= 1)

    def test_manual_width_change_and_cancelled_signal(self):
        cycle = PanelCycle(3840, 2160, 1250)
        self.assertFalse(cycle.observe(4943, 2160, 1250, 0))
        self.assertFalse(cycle.observe(3840, 2160, 1250, 0.1))
        self.assertFalse(cycle.observe(3840, 2160, 2353, 0.2))
        self.assertFalse(cycle.observe(3840, 2160, 2353, 2))
        self.assertFalse(cycle.observe(4943, 2160, 2353, 2.1))

    def test_unchanged_minimum_after_deadline_discards_the_cycle(self):
        cycle = PanelCycle(3840, 2160, 1250)
        self.assertFalse(cycle.observe(4943, 2160, 1250, 0))
        self.assertFalse(cycle.observe(4943, 2160, 1250, 1.1))
        self.assertFalse(cycle.valid)
        self.assertFalse(cycle.observe(4943, 2160, 2353, 1.2))

    def test_return_to_baseline_cancels_the_old_deadline(self):
        cycle = PanelCycle(3840, 2160, 1250)
        self.assertFalse(cycle.observe(4943, 2160, 1250, 0))
        self.assertFalse(cycle.observe(3840, 2160, 1250, 0.1))
        self.assertFalse(cycle.observe(3840, 2160, 2353, 2))
        self.assertTrue(cycle.observe(4943, 2160, 2353, 3))

    def test_conflicts_discard_the_cycle(self):
        for geometry in ((4943, 2161, 2353), (4500, 2160, 1250),
                         (4943, 2160, 2352), (4943, 2160, 2354)):
            with self.subTest(geometry=geometry):
                cycle = PanelCycle(3840, 2160, 1250)
                self.assertFalse(cycle.observe(*geometry, 0))
                self.assertFalse(cycle.valid)
                self.assertFalse(cycle.observe(4943, 2160, 2353, 0.1))

    def test_close_requires_an_observed_open(self):
        cycle = PanelCycle(3840, 2160, 2353)
        self.assertFalse(cycle.observe(2738, 2160, 1250, 0))


if __name__ == "__main__":
    unittest.main()
