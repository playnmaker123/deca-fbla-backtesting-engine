from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from deca_fbla_backtesting_engine import Rules, replay
from deca_fbla_backtesting_engine.cli import main, run_payload

DAYS = ["2025-09-08", "2025-09-09", "2025-09-10", "2025-09-11", "2025-09-12", "2025-09-15"]
RULES = Rules(positive_cash_interest=0, negative_cash_interest=0)


def order(action="SHORT_SELL", day=DAYS[0], quantity=100, symbol="DEMO", **extra):
    return dict(order_id=action+symbol+day, date=day, symbol=symbol, action=action,
                quantity=quantity, order_type="MARKET", eligible=True, **extra)


def quotes(prices=(10, 9, 8, 8, 8, 8), symbols=("DEMO",)):
    return {(symbol, day): dict(close=prices[i], tradable=True, mark_valid=True)
            for symbol in symbols for i, day in enumerate(DAYS)}


def run(orders=None, data=None, end=DAYS[2], rules=RULES):
    return replay(orders if orders is not None else [order(), order("SHORT_COVER", DAYS[1])],
                  data if data is not None else quotes(), DAYS, start=DAYS[0], end=end, rules=rules)


class ExplicitOrderTests(unittest.TestCase):
    def test_round_trip_accounting(self):
        result = run()
        self.assertTrue(result["summary"]["valid"])
        self.assertEqual(result["summary"]["ending_equity"], 100090)
        self.assertEqual(result["trades"][0]["net_pnl"], 90)

    def test_no_orders_never_generates_discretionary_trades(self):
        result = run([])
        self.assertEqual(result["orders"], [])
        self.assertEqual(result["summary"]["ending_equity"], 100000)

    def test_position_never_gets_an_automatic_discretionary_exit(self):
        result = run([order()], end=DAYS[-1])
        self.assertEqual(len(result["orders"]), 1)
        self.assertEqual(result["summary"]["open_positions"], 1)
        self.assertEqual(result["trades"], [])

    def test_no_automatic_sizing(self):
        result = run([order(quantity=17)], end=DAYS[0])
        self.assertEqual(result["open_positions"][0]["quantity"], 17)

    def test_no_ranking_input_order_is_preserved(self):
        a = order(symbol="BETA"); a["order_id"] = "z"
        b = order(symbol="ALPHA"); b["order_id"] = "a"
        result = run([a, b], quotes(symbols=("ALPHA", "BETA")), end=DAYS[0])
        self.assertEqual([x["order_id"] for x in result["orders"]], ["z", "a"])

    def test_unknown_order_policy_field_is_rejected(self):
        row = order(); row["selector"] = "private"
        with self.assertRaisesRegex(ValueError, "Unknown order fields"):
            run([row])

    def test_no_project_specific_calendar_deadline(self):
        result = replay([], {}, ["2027-01-04"], start="2027-01-04", end="2027-01-04", rules=RULES)
        self.assertTrue(result["summary"]["valid"])

    def test_explicit_quantity_rejected_not_resized(self):
        result = run([order(quantity=3000)], quotes((11, 11, 11, 11, 11, 11)), end=DAYS[0])
        self.assertEqual(result["orders"][0]["status"], "rejected")
        self.assertEqual(result["orders"][0]["quantity"], 3000)

    def test_eligibility_unknown_and_false_fail_closed(self):
        for eligibility in (None, False):
            row = order(); row["eligible"] = eligibility
            self.assertEqual(run([row])["summary"]["executed_entries"], 0)

    def test_quantity_must_be_positive_integer(self):
        for qty in (0, -1, 1.5, True, "100"):
            with self.assertRaises(ValueError):
                run([order(quantity=qty)])

    def test_duplicate_order_ids_rejected(self):
        with self.assertRaises(ValueError):
            run([order(), order()])

    def test_calendar_must_be_explicit_and_unique(self):
        with self.assertRaises(ValueError):
            replay([], {}, [DAYS[0], DAYS[0]], start=DAYS[0], end=DAYS[0])

    def test_partial_covers_allocate_costs(self):
        result = run([order(), order("SHORT_COVER", DAYS[1], 50), order("SHORT_COVER", DAYS[2], 50)])
        self.assertEqual(result["summary"]["ending_equity"], 100135)
        self.assertEqual(sum(t["net_pnl"] for t in result["trades"]), 135)

    def test_cover_cannot_exceed_position(self):
        result = run([order(), order("SHORT_COVER", DAYS[1], 101)])
        self.assertEqual(result["orders"][1]["rejection_reason"], "cover_exceeds_position")

    def test_limit_is_day_only_and_close_based(self):
        cover = order("SHORT_COVER", DAYS[1]); cover.update(order_type="LIMIT", limit_price=8)
        data = quotes(); data[("DEMO", DAYS[1])]["low"] = 7
        result = run([order(), cover], data)
        self.assertEqual(result["orders"][1]["status"], "expired")
        self.assertEqual(result["summary"]["open_positions"], 1)

    def test_halt_does_not_fabricate_a_fill(self):
        data = quotes(); data[("DEMO", DAYS[1])]["tradable"] = False
        result = run(data=data)
        self.assertEqual(result["summary"]["open_positions"], 1)

    def test_closed_submission_session_does_not_fill(self):
        data = quotes(); data[("DEMO", DAYS[0])]["submission_session_open"] = False
        self.assertEqual(run([order()], data)["summary"]["executed_entries"], 0)

    def test_missing_mark_invalidates_instead_of_erasing_position(self):
        data = quotes(); data.pop(("DEMO", DAYS[1]))
        result = run(data=data)
        self.assertFalse(result["summary"]["valid"])
        self.assertIsNone(result["summary"]["ending_equity"])
        self.assertEqual(result["summary"]["open_positions"], 1)

    def test_dividends_debit_short_account(self):
        data = quotes(); data[("DEMO", DAYS[1])]["dividend_per_share"] = 0.5
        result = run(data=data)
        self.assertEqual(result["summary"]["ending_equity"], 100040)
        self.assertEqual(result["trades"][0]["net_pnl"], 40)

    def test_integer_split_no_artificial_profit(self):
        data = quotes((10, 5, 5, 5, 5, 5)); data[("DEMO", DAYS[1])]["split_ratio"] = 2
        result = run([order(), order("SHORT_COVER", DAYS[1], 200)], data)
        self.assertEqual(result["summary"]["ending_equity"], 99990)

    def test_fractional_split_invalidates(self):
        data = quotes(); data[("DEMO", DAYS[1])]["split_ratio"] = 1/3
        self.assertFalse(run(data=data)["summary"]["valid"])

    def test_sec_settlement_is_strict(self):
        data = quotes(); data[("DEMO", DAYS[1])]["sec_suspended"] = True
        self.assertFalse(run(data=data)["summary"]["valid"])

    def test_mandatory_margin_liquidation_is_account_rule_not_strategy(self):
        data = quotes((10, 40, 40, 40, 40, 40))
        result = run([order(quantity=3000)], data, rules=replace(RULES, margin_cure_days=0))
        self.assertEqual(result["trades"][0]["reason"], "margin_liquidation")
        self.assertEqual(result["trades"][0]["exit_date"], DAYS[2])

    def test_short_losses_are_not_capped(self):
        data = quotes((10, 100, 100, 100, 100, 100))
        result = run([order(quantity=3000), order("SHORT_COVER", DAYS[1], 3000)], data)
        self.assertLess(result["summary"]["ending_equity"], 0)

    def test_fee_is_explicit_configuration_not_dated_registry(self):
        result = run(rules=replace(RULES, short_sale_fee_per_million=20))
        self.assertEqual(result["summary"]["ending_equity"], 100089.98)

    def test_interest_calendar_days(self):
        result = run([], end=DAYS[-1], rules=Rules())
        self.assertEqual([x["amount"] for x in result["cash_ledger"] if x["kind"] == "weekly_interest"], [10.27])

    def test_determinism(self):
        self.assertEqual(run(), run())

    def test_invalid_rules(self):
        for args in ({"initial_equity": 0}, {"commission": -1}, {"commission": True}, {"security_equity_fraction": 2}):
            with self.assertRaises(ValueError):
                Rules(**args)


class CliTests(unittest.TestCase):
    def payload(self):
        return json.loads((Path(__file__).resolve().parents[1]/"examples/synthetic.json").read_text())

    def test_example(self):
        self.assertEqual(run_payload(self.payload())["summary"]["ending_equity"], 100090)

    def test_unknown_scenario_fields_rejected(self):
        payload = self.payload(); payload["selector"] = "private"
        with self.assertRaises(ValueError):
            run_payload(payload)

    def test_duplicate_quote_rejected(self):
        payload = self.payload(); payload["quotes"].append(payload["quotes"][0])
        with self.assertRaises(ValueError):
            run_payload(payload)

    def test_output_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"report.json"; path.write_text("keep")
            example = Path(__file__).resolve().parents[1]/"examples/synthetic.json"
            with self.assertRaises(SystemExit):
                main([str(example), "--output", str(path)])
            self.assertEqual(path.read_text(), "keep")
