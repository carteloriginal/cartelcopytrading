import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from cartel.copy import Copier, load_settings, pending_limit_entry
from cartel.license import LicenseError, apply_instance_config
from test_license_lease import valid_config


class LimitOrdersConfigTests(unittest.TestCase):
    def service_settings(self,remote,local_enabled=True):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'instance.yaml'
            path.write_text('mode: service\ninstance: 1\nlimit_entry_enabled: '+
                            ('true' if local_enabled else 'false')+'\n')
            return load_settings(path,remote)

    def test_web_limit_orders_is_authoritative_and_missing_means_disabled(self):
        enabled=apply_instance_config({},dict(valid_config(),limitOrders=True,updatedAt='v2'))
        disabled=apply_instance_config({},valid_config())
        self.assertTrue(enabled['limit_entry_enabled'])
        self.assertFalse(disabled['limit_entry_enabled'])
        with self.assertRaisesRegex(LicenseError,'limit-orders'):
            apply_instance_config({},dict(valid_config(),limitOrders='true'))

    def test_service_mode_uses_web_boolean_and_has_no_timeout(self):
        remote=dict(valid_config(),limitOrders=True,updatedAt='v2')
        enabled=self.service_settings(remote,local_enabled=False)
        disabled=self.service_settings(dict(valid_config(),updatedAt='v3'),local_enabled=True)
        self.assertTrue(enabled['limit_entry_enabled'])
        self.assertEqual(enabled['limit_entry_seconds'],0)
        self.assertEqual(enabled['limit_entry_timeout_seconds'],0)
        self.assertFalse(disabled['limit_entry_enabled'])

    def test_standalone_keeps_local_limit_setting_and_timeout(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'instance.yaml'
            path.write_text('mode: standalone\ninstance: 1\ntrader_wallet: "0x'+'1'*40+
                '"\nratio: 0.1\nlimit_entry_enabled: true\nlimit_entry_timeout_seconds: 90\n')
            config=load_settings(path,standalone=True)
        self.assertTrue(config['limit_entry_enabled'])
        self.assertEqual(config['limit_entry_seconds'],90)
        self.assertEqual(config['limit_entry_timeout_seconds'],90)

    def test_service_limit_order_has_price_trigger_but_no_deadline(self):
        row=dict(condition='condition',token='token',entry_budget=2.,sources=['Trader'])
        book={'asks':[{'price':.5,'size':10}],'tick_size':'.01'}
        config={'limit_entry_price_offset_cents':2,'limit_entry_market_move_cents':2,
                'limit_entry_timeout_seconds':0}
        pending=pending_limit_entry(config,row,book)
        self.assertEqual(pending['limit'],.48)
        self.assertEqual(pending['market_trigger_price'],.52)
        self.assertIsNone(pending['deadline'])

    def test_updated_at_hot_applies_only_changed_web_setting(self):
        bot=Copier.__new__(Copier)
        bot.c={'_license_guard':Mock(config={'updatedAt':'v2','limitOrders':True}),
               'limit_entry_enabled':False,'limit_entry_seconds':0,
               'limit_entry_timeout_seconds':120}
        bot.store=Mock()
        bot._runtime_limit_orders_signature=('v1',False)
        self.assertTrue(bot.refresh_limit_orders_setting())
        self.assertTrue(bot.c['limit_entry_enabled'])
        self.assertEqual(bot.c['limit_entry_timeout_seconds'],0)
        self.assertFalse(bot.refresh_limit_orders_setting())
        bot.c['_license_guard'].config={'updatedAt':'v3'}
        self.assertTrue(bot.refresh_limit_orders_setting())
        self.assertFalse(bot.c['limit_entry_enabled'])


if __name__=='__main__':
    unittest.main()
