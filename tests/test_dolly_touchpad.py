import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock


path = Path(__file__).resolve().parents[1] / "hosts/dolly/touchpad/click_force.py"
spec = importlib.util.spec_from_file_location("click_force", path)
click = importlib.util.module_from_spec(spec)
spec.loader.exec_module(click)


class ClickForceTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.devices = root / "devices"
        self.pad = self.devices / "0018:2C2F:002D.0003"
        (self.pad / "hidraw").mkdir(parents=True)
        (self.pad / "hidraw/hidraw7").touch()
        self.descriptor = self.pad / "report_descriptor"
        self.descriptor.write_bytes(bytes.fromhex(
            "81 03 05 0d 85 0d 09 b0 35 6e 46 be 00 66 01 01 15 01 25 03 75 08 b1 03 05 0d"
        ))
        (root / "hidraw7").touch()
        paths = {"/sys/bus/hid/devices": self.devices, "/dev": root}
        self.enterContext(mock.patch.object(click, "Path", side_effect=paths.__getitem__))
        self.sleep = self.enterContext(mock.patch.object(click.time, "sleep"))
        self.lock = self.enterContext(mock.patch.object(click.fcntl, "flock"))
        self.ioctl = self.enterContext(mock.patch.object(click.fcntl, "ioctl", side_effect=self.transfer))
        self.identity = (24, 0x2C2F, 0x002D)
        self.replies = [(2, 13, 2), (2, 13, 3)]
        self.writes = []
        self.result = 2

    def transfer(self, device, request, buf):
        self.lock.assert_called_with(device, click.fcntl.LOCK_EX)
        self.assertEqual(Path(device.name).name, "hidraw7")
        if request == 0x80084803:
            buf[:] = struct.pack("=IHH", *self.identity)
            return 0
        if request == 0xC0024807:
            if self.writes:
                self.sleep.assert_called_once_with(0.3)
            self.assertEqual(buf, bytes([13, 0]))
            size, report, value = self.replies.pop(0)
            buf[:] = bytes([report, value])
            return size
        self.assertEqual(request, 0xC0024806)
        self.sleep.assert_not_called()
        self.writes.append(bytes(buf))
        if isinstance(self.result, OSError):
            raise self.result
        return self.result

    def test_request_firm_click_and_check_readback(self):
        for level in (1, 2):
            with self.subTest(level=level):
                self.replies = [(2, 13, level), (2, 13, 3)]
                self.writes.clear()
                self.sleep.reset_mock()
                with self.assertLogs(level="INFO") as logs:
                    click.main()
                self.assertEqual(self.writes, [bytes([13, 3])])
                self.assertEqual(self.replies, [])
                self.assertIn(f"from level {level} to 3", logs.output[-1])

    def test_already_firm(self):
        self.replies = [(2, 13, 3)]
        with self.assertLogs(level="INFO"):
            click.main()
        self.assertEqual(self.writes, [])

    def test_missing_or_ambiguous_pad(self):
        other = self.pad.rename(self.devices / "0003:2C2F:002D.0003")
        click.main()
        self.ioctl.assert_not_called()
        other.rename(self.pad)
        (self.pad / "hidraw/hidraw8").touch()
        with self.assertLogs(level="WARNING"):
            click.main()
        self.ioctl.assert_not_called()

    def test_changed_descriptor(self):
        self.descriptor.write_bytes(self.descriptor.read_bytes().replace(b"\xb0", b"\xb1"))
        with self.assertLogs(level="WARNING"):
            click.main()
        self.ioctl.assert_not_called()

    def test_reassigned_device(self):
        for identity in ((3, 0x2C2F, 0x002D), (24, 0, 0x002D), (24, 0x2C2F, 0)):
            with self.subTest(identity=identity):
                self.identity = identity
                with self.assertLogs(level="WARNING"):
                    click.main()
                self.assertEqual(len(self.replies), 2)
                self.assertEqual(self.writes, [])

    def test_invalid_initial_read(self):
        for reply in [(1, 13, 2), (2, 12, 2), (2, 13, 0), (2, 13, 4)]:
            with self.subTest(reply=reply):
                self.replies = [reply]
                with self.assertLogs(level="WARNING"):
                    click.main()
                self.assertEqual(self.writes, [])

    def test_refused_or_short_write_still_checks_readback(self):
        for result, warning in [(OSError("refused"), "failed: refused"), (1, "returned 1 instead of 2")]:
            for after in (2, 3):
                with self.subTest(result=result, after=after):
                    self.result = result
                    self.replies = [(2, 13, 2), (2, 13, after)]
                    self.writes.clear()
                    self.sleep.reset_mock()
                    with self.assertLogs(level="INFO") as logs:
                        click.main()
                    self.assertEqual(self.writes, [bytes([13, 3])])
                    self.assertEqual(self.replies, [])
                    self.assertIn(warning, logs.output[1])
                    self.assertIn("WARNING", logs.output[1])
                    self.assertTrue(logs.output[-1].endswith(str(after)))

    def test_partial_change_reports_both_levels(self):
        self.replies = [(2, 13, 1), (2, 13, 2)]
        with self.assertLogs(level="INFO") as logs:
            click.main()
        self.assertIn("from level 1", logs.output[0])
        self.assertIn("reports level 2", logs.output[-1])
        self.assertIn("WARNING", logs.output[-1])

    def test_short_readback_does_not_confirm_a_change(self):
        self.replies = [(2, 13, 2), (1, 13, 3)]
        with self.assertLogs(level="INFO") as logs:
            click.main()
        self.assertEqual(self.writes, [bytes([13, 3])])
        self.assertIn("from level 2", logs.output[0])
        self.assertIn("Invalid click threshold report", logs.output[-1])

    def test_device_disappears_while_waiting_for_lock(self):
        self.lock.side_effect = lambda *_: self.descriptor.unlink()
        with self.assertLogs(level="WARNING"):
            click.main()
        self.assertEqual(self.writes, [])
        self.ioctl.assert_not_called()
