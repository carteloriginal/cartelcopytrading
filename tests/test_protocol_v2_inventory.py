import unittest
from unittest.mock import Mock

from cartel.api import PublicAPI, MarketUnavailable
from cartel.live import Gateway, PROTOCOL_V2_EXCHANGE, protocol_v2_position_id


class ProtocolInventoryTests(unittest.TestCase):
    def setUp(self):
        self.gateway = Gateway.__new__(Gateway)
        self.gateway.client = Mock()
        self.gateway.market_lookup = Mock(return_value={
            'version': 'v2', 'clobTokenIds': '["11", "12"]',
            'positionIds': '["21", "22"]',
        })

    def test_v2_uses_position_id_for_balance_and_refresh(self):
        self.gateway.client.get_balance_allowance.return_value = {
            'balance': '5000000', 'allowances': {PROTOCOL_V2_EXCHANGE: '9000000'},
        }
        self.assertEqual(self.gateway.inventory('12', 'condition|12'), 5)
        params = self.gateway.client.get_balance_allowance.call_args.args[0]
        self.assertEqual((params.asset_type, params.token_id), ('CONDITIONAL-V2', '22'))
        self.gateway.market_lookup.assert_called_with('condition')
        self.assertEqual(self.gateway.balance('12', 'condition'), 5)
        self.gateway.refresh_token('12', 'condition')
        params = self.gateway.client.update_balance_allowance.call_args.args[0]
        self.assertEqual((params.asset_type, params.token_id), ('CONDITIONAL-V2', '22'))

    def test_v2_ignores_other_exchange_approvals(self):
        self.gateway.client.get_balance_allowance.return_value = {
            'balance': '5000000', 'allowances': {'0x' + 'a' * 40: '999999999'},
        }
        self.assertEqual(self.gateway.balance('11', 'condition'), 0)

    def test_v2_accepts_position_id_and_rejects_unknown_assets(self):
        market = self.gateway.market_lookup.return_value
        self.assertEqual(protocol_v2_position_id(market, '22'), '22')
        with self.assertRaises(ValueError):
            self.gateway.inventory('999', 'condition')
        self.gateway.client.get_balance_allowance.assert_not_called()

    def test_legacy_and_collateral_keep_existing_routes(self):
        self.gateway.market_lookup.return_value = {'version': 'v1'}
        self.gateway.client.get_balance_allowance.return_value = {
            'balance': '3000000', 'allowances': {'spender': '4000000'},
        }
        self.assertEqual(self.gateway.inventory('11', 'condition'), 3)
        params = self.gateway.client.get_balance_allowance.call_args.args[0]
        self.assertEqual((params.asset_type, params.token_id), ('CONDITIONAL', '11'))
        self.assertEqual(self.gateway.balance(), 3)
        params = self.gateway.client.get_balance_allowance.call_args.args[0]
        self.assertEqual((params.asset_type, params.token_id), ('COLLATERAL', None))

    def test_missing_v2_metadata_does_not_fall_back_to_ctf(self):
        self.gateway.market_lookup.return_value = {
            'version': 'v2', 'clobTokenIds': ['11'], 'positionIds': [],
        }
        with self.assertRaises(ValueError):
            self.gateway.inventory('11', 'condition')
        self.gateway.client.get_balance_allowance.assert_not_called()

    def test_closed_market_identity_is_available_for_reconciliation(self):
        api = PublicAPI.__new__(PublicAPI)
        api.get = Mock(side_effect=[[], [{'conditionId': 'condition', 'version': 'v2'}]])
        self.assertEqual(api.market_identity('condition', fresh=True)['version'], 'v2')
        self.assertEqual(api.get.call_args.kwargs, {'condition_ids': 'condition', 'closed': 'true'})

    def test_missing_market_remains_unavailable(self):
        api = PublicAPI.__new__(PublicAPI)
        api.get = Mock(side_effect=[[], []])
        with self.assertRaises(MarketUnavailable):
            api.market_identity('condition', fresh=True)


if __name__ == '__main__':
    unittest.main()
