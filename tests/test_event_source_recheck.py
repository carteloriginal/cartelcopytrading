import unittest

from cartel.live import event_source_recheck_required


class EventSourceRecheckTests(unittest.TestCase):
    def test_confirmed_activity_top_up_skips_lagging_positions_recheck(self):
        rows = [
            {"source_trade_confirmed": True},
            {"source_trade_confirmed": True},
        ]
        self.assertFalse(event_source_recheck_required(True, rows))

    def test_unconfirmed_or_incomplete_rows_keep_safety_recheck(self):
        self.assertTrue(event_source_recheck_required(
            True, [{"source_trade_confirmed": True}, {"source_trade_confirmed": False}]
        ))
        self.assertTrue(event_source_recheck_required(True, [{}]))
        self.assertTrue(event_source_recheck_required(True, []))

    def test_new_event_does_not_add_a_redundant_positions_recheck(self):
        self.assertFalse(event_source_recheck_required(False, [{}]))


if __name__ == "__main__":
    unittest.main()
