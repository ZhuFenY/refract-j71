import unittest

from core import patch, target


class J71TargetTests(unittest.TestCase):
    def test_target_and_patch_graph(self):
        config = target.load("j71-macos12")
        selection = patch.select(config)

        self.assertEqual(config["device"]["model"], "j71bap")
        self.assertEqual(config["device"]["soc"], "t8010")
        self.assertEqual(config["bases"]["kc"], "kc.macos_host_clean")
        self.assertEqual(selection["dt"][0].id, "dt.base")
        self.assertEqual(selection["kc"][0].id, "kc.macos_host_clean")
        self.assertEqual(
            [item.id for item in selection["rootfs"]],
            [
                "rootfs.macos_base",
                "rootfs.macos_userland",
                "rootfs.macos_data",
                "rootfs.set_roles",
            ],
        )


if __name__ == "__main__":
    unittest.main()
