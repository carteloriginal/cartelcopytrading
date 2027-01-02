import tempfile
import time
import unittest
from collections import Counter
from types import SimpleNamespace

from cartel.copy import Copier
from cartel.live import LiveStore
from cartel.reconcile import proportional_exit_plan


class ProportionalManualExitTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = LiveStore(self.directory.name, 1000)
        self.cid = 'condition'
        self.store.state['positions'][self.cid] = dict(
            condition=self.cid, token='token', title='Market', outcome='Yes',
            status='open', event_key='market:example', event_source='leader',
            sources=['leader'], source_sizes={'leader': 1000.}, copy_ratio=.1,
            quantity=100., cost=20., debit=20., fees=0., avg_price=.2,
            initial_quantity=100., rate=0., exponent=1., opened_at=1.,
        )
        self.bot = Copier.__new__(Copier)
        self.bot.store = self.store
        self.bot.c = dict(follow_source_changes=True, ratio=.1, live_max_slippage=.02)
        self.bot.api = SimpleNamespace(
            settlement=lambda *args: None,
            book=lambda *args: {'bids': [{'price': '.5', 'size': '10000'}],
                                'asks': [{'price': '.51', 'size': '10000'}],
                                'tick_size': '.01', 'min_order_size': 5},
        )
        self.bot.traders = [('leader', '0x' + 'a' * 40)]
        self.orders = []

        def submit(kind, data):
            self.orders.append((kind, dict(data)))
            self.store.state['live_orders'][str(len(self.orders))] = dict(
                condition=self.cid, side='SELL', done=True)
        self.bot.execute = submit
        self.manual_buy(50)
        self.pos['manual_protected_quantity'] = 50.  # legacy saved state

    @property
    def pos(self):
        return self.store.state['positions'][self.cid]

    def manual_buy(self, quantity):
        key = 'manual-' + str(len(self.store.state.get('manual_buy_keys', [])))
        self.store.commit('LIVE_MANUAL_BUY', dict(condition=self.cid, token='token',
            fills=[dict(key=key, quantity=quantity, price=.2, fee=0., trade_at=2.)]))

    def source_sell(self, quantity, key):
        self.bot.follow_confirmed_source_sell('leader', dict(conditionId=self.cid,
            asset='token', size=quantity, timestamp=time.time(), dedupeId=key,
            event='market:example'))

    def fill(self, quantity):
        kind, request = self.orders[-1]
        order_id = 'filled-' + str(len(self.store.state.get('recent_live_fills', [])))
        self.store.state.setdefault('live_orders', {})[order_id] = dict(
            id=order_id, condition=self.cid, token='token', side='SELL',
            quantity=request['quantity'], row=self.pos.copy(), version=2,
            sale={**{k: request[k] for k in ('reason', 'source_target', 'source_name',
                    'source_remaining', 'direct_source_sell', 'proportional_source_exit') if k in request},
                  'close_all': kind == 'SELL'}, fills=[], accounted=0.,
        )
        self.store.commit('LIVE_FILL', dict(order_id=order_id, key=order_id,
            quantity=quantity, price=.5, gross=quantity * .5, fee=0.))

    def test_sequential_sales_and_manual_buy_between_sales(self):
        self.source_sell(200, 'sell-1')
        self.assertAlmostEqual(self.orders[-1][1]['quantity'], 30.)
        self.fill(30)
        self.manual_buy(50)
        self.source_sell(200, 'sell-2')
        self.assertAlmostEqual(self.orders[-1][1]['quantity'], 42.5)
        self.fill(42.5)
        self.assertAlmostEqual(self.pos['quantity'], 127.5)
        self.source_sell(600, 'sell-3')
        self.assertEqual(self.orders[-1][0], 'SELL')
        self.assertAlmostEqual(self.orders[-1][1]['quantity'], 127.5)
        self.fill(127.5)
        self.assertEqual(self.pos['status'], 'sold')
        self.assertEqual(self.bot.c['ratio'], .1)

    def test_manual_buy_while_partial_exit_is_pending(self):
        self.source_sell(200, 'sell-1')
        self.fill(10)
        self.manual_buy(50)
        self.source_sell(200, 'sell-2')
        self.assertAlmostEqual(self.orders[-1][1]['quantity'], 62.5)
        self.fill(62.5)
        self.assertAlmostEqual(self.pos['quantity'], 127.5)

    def test_partial_execution_and_duplicate_observation_do_not_oversell(self):
        self.source_sell(200, 'sell-1')
        self.fill(10)
        self.source_sell(200, 'sell-1')
        self.assertEqual(len(self.orders), 1)
        self.bot._follow_sources([('leader', [dict(conditionId=self.cid, asset='token', size=800)])],
            {}, __import__('collections').Counter(), [], snapshot_at=time.time())
        self.assertAlmostEqual(self.orders[-1][1]['quantity'], 20.)
        self.source_sell(200, 'sell-2')
        self.assertAlmostEqual(self.orders[-1][1]['quantity'], 50.)

    def test_planner_preserves_manual_excess_until_source_sells(self):
        self.assertEqual(proportional_exit_plan(150, {'a': 1000}, {'a': 1000}), 150)
        self.assertEqual(proportional_exit_plan(150, {'a': 1000}, {'a': 800}), 120)
        self.assertEqual(proportional_exit_plan(140, {'a': 800}, {'a': 800}, 120), 120)
        self.assertEqual(proportional_exit_plan(140, {'a': 800}, {'a': 600}, 120), 90)
        self.assertEqual(proportional_exit_plan(140, {'a': 800}, {'a': 0}, 120), 0)

    def test_lagging_snapshot_and_late_sell_do_not_sell_twice(self):
        now = time.time()-10
        self.bot.follow_confirmed_source_sell('leader', dict(conditionId=self.cid,
            asset='token', size=200, timestamp=now, dedupeId='sell-1', event='market:example'))
        self.fill(30)
        self.bot._follow_sources([('leader', [dict(conditionId=self.cid, asset='token',
            size=1000, last_event_at=now-10)])], {}, Counter(), [], snapshot_at=now+1)
        self.assertEqual(len(self.orders), 1)
        self.assertEqual(self.pos['source_exit_baseline']['leader'], 800)
        self.bot._follow_sources([('leader', [dict(conditionId=self.cid, asset='token',
            size=600, last_event_at=now+2)])], {}, Counter(), [], snapshot_at=now+3)
        self.assertAlmostEqual(self.orders[-1][1]['quantity'], 30)
        self.fill(30)
        self.bot.follow_confirmed_source_sell('leader', dict(conditionId=self.cid,
            asset='token', size=200, timestamp=now+2, dedupeId='sell-2', event='market:example'))
        self.assertEqual(len(self.orders), 2)

    def test_pending_sale_check_uses_whole_lot_target(self):
        from cartel.activity_watch import pending_sell_needs_reconciliation
        notice = dict(tokens={'token': dict(side='SELL')})
        self.source_sell(200, 'sell-1')
        self.assertTrue(pending_sell_needs_reconciliation(
            self.bot, 'leader', 'market:example', notice, []))
        self.fill(30)
        self.assertFalse(pending_sell_needs_reconciliation(
            self.bot, 'leader', 'market:example', notice, []))

    def test_exchange_inventory_discovered_before_exit_is_proportional(self):
        self.source_sell(200, 'sell-1')
        self.store.commit('LIVE_INVENTORY_SYNC', dict(condition=self.cid, token='token',
            actual=200., expected=150., reason='SELL', proportional_exit=True))
        self.assertAlmostEqual(self.pos['source_exit_target'], 160.)
        self.assertAlmostEqual(self.pos['quantity']-self.pos['source_exit_target'], 40.)


if __name__ == '__main__':
    unittest.main()
