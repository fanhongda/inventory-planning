"""
One day-by-day timeline behind every "when does it run out" figure in the review.

A report showed one SKU as a persistent positive bias in the replenishment chapter and
as out of stock today in the forward chapter. Both were partly right — it had bought
too much, too late, and the catch-up had not landed — but the forward figure was also
wrong in four ways, and the report's sections disagreed with each other in two more:

  * the order book was taken off the shelf and the full forecast counted on top;
  * a PO landing inside the lead time counted for nothing;
  * the earliest PO line decided for all of them, so a small past-due line made every
    unit on order count as arriving today and hid the stockout;
  * an undated open PO was invisible to the review, though the plan dates it;
  * the supply-gap list measured cover without the order book, so a SKU could be
    "out today" in one section and absent from the gap list above it;
  * "materials to act on" could say push out while "open POs to change" said pull in.

All numbers here are synthetic.
"""

from datetime import date

import pandas as pd
import pytest

from inventory_planning.analytics.purchase_recommender import (
    ACTION_REVIEW_TIMING, withhold_pushout_on_projected_stockout,
)
from inventory_planning.policy.diagnostics import DiagnosticsAnalyzer
from inventory_planning.reporting.kpi_report import KPIReport

AS_OF = date(2026, 3, 2)


def _day(n: int) -> pd.Timestamp:
    return pd.Timestamp(AS_OF) + pd.Timedelta(days=n)


def _attrs(lead=60, monthly=30.0, cost=10.0):
    """30 a month is 1 a day: the stock on hand is the days of cover."""
    return pd.DataFrame({"sku": ["A"], "demand_mean": [monthly], "unit_cost": [cost],
                         "lead_time_days": [lead]})


def _stock(qty):
    return pd.DataFrame({"sku": ["A"], "qty_on_hand": [float(qty)]})


def _risk(on_hand=20, open_po=None, open_so=None, **kwargs):
    return DiagnosticsAnalyzer().forward(_attrs(**kwargs), _stock(on_hand),
                                         open_po=open_po, open_so=open_so, as_of=AS_OF)


def _row(risk):
    assert len(risk.stockout), "expected a stockout"
    return risk.stockout.set_index("sku").loc["A"]


class TestAPOInsideTheLeadTimeEndsTheShortage:
    def test_a_late_delivery_still_ends_the_shortage_the_day_it_lands(self):
        """20 days of stock, 100 landing on day 30 (and serving that day): bare on
        days 21–29, not for the forty days to the end of the lead time."""
        po = pd.DataFrame({"sku": ["A"], "open_qty": [100.0],
                           "committed_delivery": [_day(30)]})
        row = _row(_risk(open_po=po))
        assert row["days_to_stockout"] == 20
        assert row["qty_at_risk"] == pytest.approx(9.0)
        assert row["days_short"] == 9
        assert row["recovers_day"] == 30
        assert row["cover"] == "too late"

    def test_with_nothing_on_order_the_whole_lead_time_is_lost(self):
        row = _row(_risk())
        assert row["qty_at_risk"] == pytest.approx(40.0)
        assert row["cover"] == "none"


class TestEveryLineLandsOnItsOwnDay:
    def test_a_small_past_due_line_does_not_bring_the_rest_forward(self):
        """
        5 units past due and 100 landing on day 50. Taking the earliest date for all of
        them counted 105 as arriving today and the SKU vanished from the risk list.
        """
        po = pd.DataFrame({"sku": ["A", "A"], "open_qty": [5.0, 100.0],
                           "committed_delivery": [_day(-10), _day(50)]})
        row = _row(_risk(open_po=po))
        assert row["days_to_stockout"] == 20
        assert row["qty_at_risk"] == pytest.approx(29.0)
        assert row["inbound_past_due_qty"] == pytest.approx(5.0)
        assert row["inbound_day"] == 50

    def test_past_due_alone_is_reported_as_past_due_not_covered(self):
        po = pd.DataFrame({"sku": ["A"], "open_qty": [500.0],
                           "committed_delivery": [_day(-3)]})
        row = _row(_risk(open_po=po))
        assert row["cover"] == "past due"
        assert row["qty_at_risk"] == pytest.approx(40.0)

    def test_an_undated_line_is_dated_from_its_order_date_and_the_lead_time(self):
        """Ordered 40 days ago on a 60-day lead time: it lands on day 20, in time."""
        po = pd.DataFrame({"sku": ["A"], "open_qty": [100.0],
                           "order_date": [_day(-40)]})
        risk = _risk(open_po=po)
        assert "A" not in set(risk.stockout["sku"])
        assert risk.inbound.iloc[0]["status"] == "estimated"
        assert risk.inbound.iloc[0]["day"] == 20

    def test_a_line_with_no_date_at_all_is_shown_not_counted(self):
        po = pd.DataFrame({"sku": ["A"], "open_qty": [100.0]})
        row = _row(_risk(open_po=po))
        assert row["inbound_undated_qty"] == pytest.approx(100.0)
        assert row["qty_at_risk"] == pytest.approx(40.0)


class TestTheOrderBookIsCountedOnce:
    def test_customer_orders_are_part_of_the_forecast_not_on_top_of_it(self):
        """
        50 on hand, 50 on order for today, 1 a day forecast, 60-day lead time. The
        order book is the first 50 days of the forecast, so the shelf is bare from day
        51: 10 short. Taking the book off the shelf and then counting the forecast too
        made it 60.
        """
        so = pd.DataFrame({"sku": ["A"], "open_qty": [50.0],
                           "customer_request_date": [_day(0)]})
        row = _row(_risk(on_hand=50, open_so=so))
        assert row["qty_at_risk"] == pytest.approx(10.0)
        assert row["days_to_stockout"] == 50

    def test_an_order_book_above_the_stock_is_short_today(self):
        so = pd.DataFrame({"sku": ["A"], "open_qty": [80.0]})
        row = _row(_risk(on_hand=50, open_so=so))
        assert row["days_to_stockout"] == 0
        assert row["qty_at_risk"] == pytest.approx(30.0)

    def test_the_book_is_spent_on_its_due_date(self):
        """A large order due on day 45 does not empty the shelf on day 0."""
        so = pd.DataFrame({"sku": ["A"], "open_qty": [70.0],
                           "customer_request_date": [_day(45)]})
        row = _row(_risk(on_hand=60, open_so=so))
        assert row["days_to_stockout"] == 44


class TestThePlanDoesNotPushOutWhatTheTimelineRunsShortOf:
    def test_a_push_out_on_a_sku_that_runs_out_is_withheld(self):
        recs = pd.DataFrame({"sku": ["A", "B"],
                             "recommended_action": ["PUSH-OUT-OPEN-PO", "PUSH-OUT-OPEN-PO"],
                             "pushout_open_po_qty": [500.0, 300.0]})
        stockout = pd.DataFrame({"sku": ["A"]})
        out = withhold_pushout_on_projected_stockout(recs, stockout, verbose=False)
        a, b = out.set_index("sku").loc["A"], out.set_index("sku").loc["B"]
        assert a["recommended_action"] == ACTION_REVIEW_TIMING
        assert a["pushout_open_po_qty"] == 0
        assert a["timeline_check"] == "short in lead time"
        assert b["recommended_action"] == "PUSH-OUT-OPEN-PO"
        assert b["pushout_open_po_qty"] == 300

    def test_no_stockout_changes_nothing(self):
        recs = pd.DataFrame({"sku": ["A"], "recommended_action": ["PUSH-OUT-OPEN-PO"],
                             "pushout_open_po_qty": [500.0]})
        out = withhold_pushout_on_projected_stockout(recs, pd.DataFrame(columns=["sku"]),
                                                     verbose=False)
        assert out.iloc[0]["recommended_action"] == "PUSH-OUT-OPEN-PO"


class TestTheReportSectionsAgree:
    """Short today, long once a late catch-up order lands."""

    @pytest.fixture
    def forward(self):
        po = pd.DataFrame({"sku": ["A", "A"], "po_number": ["P1", "P2"],
                           "open_qty": [100.0, 400.0],
                           "committed_delivery": [_day(30), _day(55)]})
        return _risk(open_po=po)

    def test_a_sku_out_before_its_delivery_is_in_the_supply_gap_list(self, forward):
        # The plan's own cover would not flag it: no supply_gap on the recommendation.
        recs = pd.DataFrame({"sku": ["A"], "supply_gap": [False],
                             "recommended_action": ["NO-ACTION"]})
        html = KPIReport()._supply_gaps(recs, _attrs(), forward)
        assert "Supply gap" in html and ">A<" in html

    def test_materials_and_po_lines_do_not_contradict(self, forward):
        recs = pd.DataFrame({"sku": ["A"], "recommended_action": ["PUSH-OUT-OPEN-PO"],
                             "pushout_open_po_qty": [400.0], "suggested_po_qty": [0.0]})
        html = KPIReport()._materials_to_adjust(recs, _attrs(), forward)
        assert "PUSH-OUT" not in html

    def test_only_the_line_that_lands_late_is_called_late(self, forward):
        """
        P1 lands on day 30, after the shelf empties on day 20: pull it in. P2 lands on
        day 55, after the shortage is already over — calling it "arrives too late" was
        the per-SKU reading.
        """
        html = KPIReport()._pos_to_adjust(None, forward, _attrs())
        assert "P1" in html and "Pull in" in html
        assert "P2" not in html
