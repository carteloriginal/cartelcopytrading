import tempfile
import unittest

from cartel.copy import position_paid_fees
from cartel.live import LiveStore


class MarketFeeTests(unittest.TestCase):
    def test_entry_and_partial_and_final_exit_fees(self):
        self.assertAlmostEqual(position_paid_fees({
            'fees': 0.02, 'entry_fees_total': 0.07,
            'partial_sale_fees': 0.03, 'sale_fees': 0.01,
        }), 0.11)
        self.assertAlmostEqual(position_paid_fees({'fees': 0.07}), 0.07)
        self.assertEqual(position_paid_fees({}), 0)

    def test_settlement_reports_entry_fee_without_new_execution_fee(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LiveStore(directory, 100)
            store.state['positions']['condition'] = {
                'condition': 'condition', 'token': 'token', 'title': 'Market',
                'status': 'open', 'quantity': 10.2, 'debit': 8.74,
                'fees': 0.07, 'partial_pnl': 0.0,
            }
            store.commit('LIVE_SETTLE', {'condition': 'condition', 'payout': 1.0})
            close = store.state['telemetry_events'][-1]
            self.assertEqual(close['type'], 'CLOSE')
            self.assertEqual(close['fee'], 0)
            self.assertAlmostEqual(close['marketFees'], 0.07)


if __name__ == '__main__':
    unittest.main()
