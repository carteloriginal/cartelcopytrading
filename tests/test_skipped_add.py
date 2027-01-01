import tempfile
import unittest

from cartel.live import LiveStore


class SkippedAddTests(unittest.TestCase):
    def test_open_same_token_is_add_and_retries_are_deduplicated(self):
        with tempfile.TemporaryDirectory() as root:
            store = LiveStore(root, 100)
            store.state['positions']['market|lot'] = {
                'condition': 'market|lot', 'status': 'open', 'token': 'yes', 'quantity': 10,
            }
            row = dict(condition='market|lot', token='yes', target_quantity=2, price=.56)
            store.record_skipped_buy('event', row, 'insufficient_balance', 'No cash',
                                     available_cash=3.51, required_cash=8.17)
            store.record_skipped_buy('event', row, 'insufficient_balance', 'No cash',
                                     available_cash=3.51, required_cash=8.17)
            events = store.state['telemetry_events']
            self.assertEqual(len(events), 1)
            self.assertTrue(events[0]['isAdd'])
            self.assertEqual(events[0]['tokens'], 2)
            self.assertEqual(events[0]['availableCash'], 3.51)

    def test_opposite_token_and_closed_position_are_new_entries(self):
        with tempfile.TemporaryDirectory() as root:
            store = LiveStore(root, 100)
            store.state['positions']['market'] = {'condition': 'market', 'status': 'open', 'token': 'yes', 'quantity': 10}
            store.record_skipped_buy('event', dict(condition='market', token='no', price=.4),
                                     'insufficient_balance', 'No cash')
            store.state['positions']['market']['status'] = 'sold'
            store.record_skipped_buy('event', dict(condition='market', token='yes', price=.6),
                                     'insufficient_balance', 'No cash')
            self.assertEqual([event['isAdd'] for event in store.state['telemetry_events']], [False, False])

    def test_new_source_size_records_a_new_skipped_add(self):
        with tempfile.TemporaryDirectory() as root:
            store = LiveStore(root, 100)
            row = dict(condition='market', token='yes', price=.6, source_add_sizes={'trader': 10})
            for size in (10, 10, 15):
                store.record_skipped_buy('event', dict(row, source_add_sizes={'trader': size}),
                                         'insufficient_balance', 'No cash', is_add=True)
            self.assertEqual(len(store.state['telemetry_events']), 2)


if __name__ == '__main__':
    unittest.main()
