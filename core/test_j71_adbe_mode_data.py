import plistlib
import unittest

from patches.device.t8010.macos12.impl.kc.adbe_mode_data import j71_mode_elements


class J71AdbeModeDataTests(unittest.TestCase):
    # Synthetic values only; not an assertion about device timing.
    args = dict(timing_id=3, color_id=8, horizontal_rate_q16=1234, vertical_rate_q16=5678)

    def test_portrait_dimensions_and_plist_round_trip(self):
        data = j71_mode_elements(**self.args)
        timing, = data["TimingElements"]
        self.assertEqual(timing["HorizontalAttributes"]["Active"], 1536)
        self.assertEqual(timing["VerticalAttributes"]["Active"], 2048)
        self.assertEqual(timing["HorizontalAttributes"]["PreciseSyncRate"], 1234)
        self.assertEqual(timing["VerticalAttributes"]["SyncRate"], 5678)
        self.assertEqual([entry["ID"] for entry in data["ColorElements"]], [8, 9])
        self.assertEqual(plistlib.loads(plistlib.dumps(data)), data)

    def test_requires_explicit_valid_mode_values(self):
        cases = dict(timing_id=0, color_id=0xFFFFFFFF,
                     horizontal_rate_q16=True, vertical_rate_q16=-1)
        for key, invalid in cases.items():
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                j71_mode_elements(**{**self.args, key: invalid})
        with self.assertRaises(TypeError):
            j71_mode_elements()
