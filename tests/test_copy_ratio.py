import unittest

from cartel.license import apply_instance_config
from test_license_lease import valid_config


class CopyRatioTests(unittest.TestCase):
    def test_licensed_config_preserves_thousandths(self):
        for ratio in (0.001, 0.002, 0.005, 0.025, 1.001, 99.999, 100):
            with self.subTest(ratio=ratio):
                remote = valid_config()
                remote['ratio'] = ratio
                config = apply_instance_config({}, remote)
                self.assertEqual(config['ratio'], ratio)
                self.assertEqual(config['assigned_traders'][0]['multiplier'], ratio)


if __name__ == '__main__':
    unittest.main()
