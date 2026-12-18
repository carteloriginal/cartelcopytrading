import tempfile
import unittest

from cartel.live import LiveStore, account_trade_legs


class ManualInventorySyncTests(unittest.TestCase):
    def test_account_trade_legs_identifies_external_taker_and_maker_buys(self):
        wallet = "0x" + "a" * 40
        trade = {
            "trader_side": "TAKER",
            "side": "BUY",
            "asset_id": "token-a",
            "taker_order_id": "external-taker",
            "size": "3",
            "price": "0.20",
            "maker_orders": [
                {"maker_address": wallet.upper().replace("0X", "0x"),
                 "asset_id": "token-a", "side": "BUY", "order_id": "external-maker",
                 "matched_amount": "2", "price": "0.21"},
                {"maker_address": wallet, "asset_id": "token-b", "side": "BUY",
                 "order_id": "other-token", "matched_amount": "4", "price": "0.3"},
            ],
        }

        legs = account_trade_legs(trade, wallet, "token-a", "BUY", {"bot-order"})

        self.assertEqual(legs, [
            ("external-taker", "3", "0.20", False),
            ("external-maker", "2", "0.21", True),
        ])

    def test_manual_buy_updates_only_the_existing_position_once(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LiveStore(directory, 100)
            condition = "condition-a"
            store.state["positions"][condition] = {
                "condition": condition, "token": "token-a", "title": "Test market",
                "slug": "test-market", "event_key": "market:test-market", "outcome": "Yes",
                "status": "open", "quantity": 10.0, "cost": 2.0, "debit": 2.0,
                "fees": 0.0, "avg_price": 0.2, "initial_quantity": 10.0,
                "rate": 0.0, "exponent": 1.0,
            }
            payload = {
                "condition": condition, "token": "token-a",
                "fills": [{"key": "trade-1:order-1", "quantity": 5.0,
                           "price": 0.22, "fee": 0.01, "trade_at": 100}],
            }

            store.commit("LIVE_MANUAL_BUY", payload)
            store.commit("LIVE_MANUAL_BUY", payload)

            position = store.state["positions"][condition]
            self.assertEqual(position["quantity"], 15.0)
            self.assertAlmostEqual(position["cost"], 3.1)
            self.assertAlmostEqual(position["avg_price"], 3.1 / 15.0)
            self.assertEqual(position["initial_quantity"], 15.0)
            self.assertEqual(store.state["manual_buy_keys"], ["trade-1:order-1"])
            self.assertEqual(len(store.state["telemetry_events"]), 1)


if __name__ == "__main__":
    unittest.main()
