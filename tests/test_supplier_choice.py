"""
One lead time per SKU, chosen once, used everywhere.

The case: a SKU bought almost entirely from one supplier at 70 days, with a few
receipts from a second source at 10. The parameters sheet showed 70. The safety stock,
the reorder point and every undated open-PO arrival were built on 8, because two stages
chose the *shortest* lead time while the policy layer chose the supplier used most. On
a 10-day reorder point the 9,000 units on hand were already enough, so the whole 60,000
on order was recommended for push-out, on a SKU short by two months of demand.

All numbers here are synthetic.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))

from inventory_planning.analytics.inventory_projector import InventoryProjector
from inventory_planning.analytics.purchase_recommender import (
    ACTION_REVIEW_LEAD_TIME,
    lead_time_conflicts,
    withhold_pushout_on_lead_time_conflict,
)
from inventory_planning.analytics.safety_stock import SafetyStockCalculator
from inventory_planning.policy.assemble import build_sku_attributes
from inventory_planning.readers.open_po_reader import OpenPOReader
from inventory_planning.readers.supplier_choice import (
    choose_ordering_supplier,
    ordering_lead_time,
)

CONFIG_DIR = Path(__file__).parents[1] / "config"
SKU = "SKU-RUNNER"
MAIN_LT, SPOT_LT = 70.0, 10.0


def _supplier_lt():
    """The spot supplier is first and fastest — every way a naive pick goes wrong."""
    return pd.DataFrame([
        {"sku": SKU, "supplier": "SPOT", "wma_lead_time_days": SPOT_LT,
         "lt_std_days": 4.0, "sample_count": 2, "incoterm": "FOB",
         "last_po_date": pd.Timestamp("2026-10-01")},
        {"sku": SKU, "supplier": "MAIN", "wma_lead_time_days": MAIN_LT,
         "lt_std_days": 30.0, "sample_count": 9, "incoterm": "FOB",
         "last_po_date": pd.Timestamp("2026-09-01")},
    ])


def _classified(demand=6500.0, sigma=200.0):
    return pd.DataFrame([{
        "sku": SKU, "location_id": "DC-01", "stocking_class": "stocking-high",
        "service_level": 0.95, "z_score": 1.645,
        "demand_mean_rolling": demand, "demand_std_rolling": sigma,
        "demand_mean": demand, "demand_std": sigma,
    }])


# ── The rule ─────────────────────────────────────────────────────────────────


class TestTheSupplierUsedMostSetsTheLeadTime:

    def test_most_receipts_wins_over_fastest(self):
        chosen = choose_ordering_supplier(_supplier_lt())
        assert len(chosen) == 1
        assert chosen["supplier"].iloc[0] == "MAIN"
        assert ordering_lead_time(_supplier_lt())[SKU] == MAIN_LT

    def test_order_count_outranks_receipts_where_supplied(self):
        lt = _supplier_lt().assign(order_count=[30, 4])
        assert choose_ordering_supplier(lt)["supplier"].iloc[0] == "SPOT"

    def test_a_tie_is_settled_the_same_way_every_time(self):
        lt = _supplier_lt().assign(sample_count=[5, 5],
                                   last_po_date=pd.Timestamp("2026-09-01"))
        first = choose_ordering_supplier(lt)["supplier"].iloc[0]
        again = choose_ordering_supplier(lt.iloc[::-1])["supplier"].iloc[0]
        assert first == again == "MAIN"     # slower lead time on a genuine tie

    def test_the_chosen_row_is_one_supplier_not_a_blend(self):
        lt = _supplier_lt()
        lt.loc[lt["supplier"] == "MAIN", "incoterm"] = np.nan
        row = choose_ordering_supplier(lt).iloc[0]
        assert row["supplier"] == "MAIN" and pd.isna(row["incoterm"])

    def test_empty_input(self):
        assert choose_ordering_supplier(_supplier_lt().iloc[0:0]).empty
        assert ordering_lead_time(None).empty


# ── Every stage uses it ──────────────────────────────────────────────────────


class TestEveryStageAgrees:

    def test_safety_stock_uses_the_main_supplier(self):
        ss = SafetyStockCalculator(CONFIG_DIR).calculate(
            _classified(), _supplier_lt(), review_period_days=7)
        assert ss["wma_lead_time_days"].iloc[0] == MAIN_LT

    def test_undated_open_po_is_dated_by_the_main_supplier(self):
        po = pd.DataFrame([{"sku": SKU, "order_date": pd.Timestamp("2026-12-01"),
                            "committed_delivery": pd.NaT, "delivery_estimated": True,
                            "open_qty": 60000.0}])
        filled = OpenPOReader(CONFIG_DIR).fill_estimated_delivery(po, _supplier_lt())
        expected = pd.Timestamp("2026-12-01") + pd.Timedelta(days=MAIN_LT)
        assert filled["committed_delivery"].iloc[0] == expected

    def test_parameters_and_recommendation_show_one_lead_time(self):
        attributes, _ = build_sku_attributes(_classified(), _supplier_lt())
        ss = SafetyStockCalculator(CONFIG_DIR).calculate(
            _classified(), _supplier_lt(), review_period_days=7)
        assert attributes["lead_time_days"].iloc[0] == ss["wma_lead_time_days"].iloc[0]


# ── The reported case end to end ─────────────────────────────────────────────


class TestTheReportedPushOut:

    def _project(self):
        ss = SafetyStockCalculator(CONFIG_DIR).calculate(
            _classified(), _supplier_lt(), review_period_days=7)
        schedule = pd.DataFrame([{
            "sku": SKU, "total_open_po_qty": 60000.0, "inbound_past_due_qty": 0.0,
            "inbound_due_qty": 0.0, "inbound_beyond_qty": 60000.0,
            "days_to_next_arrival": 30.0,     # lands before the shelf empties: no supply gap
        }])
        stock = pd.DataFrame([{
            "sku": SKU, "qty_on_hand": 9000.0, "qty_in_transit_adj": 0.0,
            "total_open_po_qty": 60000.0, "effective_position": 9000.0 + 60000.0,
        }])
        return InventoryProjector(CONFIG_DIR).project(ss, stock, schedule).iloc[0]

    def test_the_target_is_built_on_the_long_lead_time(self):
        row = self._project()
        # 70 + 7 days of 6,500 a month is ~16,700 before any safety stock.
        assert row["should_be_inventory"] > 16000
        assert row["should_be_inventory"] > row["qty_on_hand"]

    def test_the_whole_open_po_is_not_pushed_out(self):
        row = self._project()
        assert row["pushout_open_po_qty"] < 60000


# ── The guard ────────────────────────────────────────────────────────────────


def _recs(action="PUSH-OUT-OPEN-PO", used=SPOT_LT, qty=60000.0):
    return pd.DataFrame([{"sku": SKU, "recommended_action": action,
                          "wma_lead_time_days": used, "pushout_open_po_qty": qty}])


def _attrs(shown=MAIN_LT):
    return pd.DataFrame([{"sku": SKU, "lead_time_days": shown}])


class TestAPushOutOnAnUnseenLeadTimeIsWithheld:

    def test_conflict_is_found(self):
        assert list(lead_time_conflicts(_recs(), _attrs())["sku"]) == [SKU]

    def test_pushout_is_withheld(self, capsys):
        out = withhold_pushout_on_lead_time_conflict(_recs(), _attrs()).iloc[0]
        assert out["recommended_action"] == ACTION_REVIEW_LEAD_TIME
        assert out["pushout_open_po_qty"] == 0
        assert out["lead_time_check"] == "conflict"
        assert "LEAD-TIME CONFLICT" in capsys.readouterr().out

    def test_other_actions_are_flagged_not_changed(self):
        out = withhold_pushout_on_lead_time_conflict(
            _recs(action="PURCHASE-REQUEST"), _attrs(), verbose=False).iloc[0]
        assert out["recommended_action"] == "PURCHASE-REQUEST"
        assert out["lead_time_check"] == "conflict"

    @pytest.mark.parametrize("used", [MAIN_LT, 69.2, 70.8])
    def test_agreement_within_rounding_is_left_alone(self, used):
        out = withhold_pushout_on_lead_time_conflict(
            _recs(used=used), _attrs(), verbose=False).iloc[0]
        assert out["recommended_action"] == "PUSH-OUT-OPEN-PO"
        assert out["pushout_open_po_qty"] == 60000
        assert out["lead_time_check"] == "ok"

    def test_missing_inputs_are_a_no_op(self):
        recs = _recs()
        assert withhold_pushout_on_lead_time_conflict(recs, None, verbose=False)[
            "recommended_action"].iloc[0] == "PUSH-OUT-OPEN-PO"
