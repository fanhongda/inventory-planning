"""
History cannot be dated after today.

A demand matrix exported with the planning system's forecast in the columns after the
last actual month was read as two years of sales. The newest twelve months — the ones
every statistic uses — were all forecast: CV 0.03, a backtest of one forecast against
another, and a run anchored two years ahead. All numbers here are synthetic.
"""

import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))

from inventory_planning.policy.service import latest_observed_date
from inventory_planning.readers.future_dates import drop_future_periods, drop_future_sales

TODAY = date(2026, 12, 18)


def _matrix(first="2025-01", last="2028-11"):
    periods = pd.period_range(first, last, freq="M")
    rng = np.random.default_rng(0)
    return pd.DataFrame({"SKU-A": rng.integers(2000, 10000, len(periods)).astype(float),
                         "SKU-B": 0.0}, index=pd.PeriodIndex(periods, name="period"))


class TestADemandMatrixLosesItsForecastColumns:

    def test_periods_after_today_are_dropped(self):
        kept, report = drop_future_periods(_matrix(), today=TODAY)
        assert kept.index.max() == pd.Period("2026-12", "M")
        assert report.dropped
        assert report.periods[0] == "2027-01" and report.periods[-1] == "2028-11"
        assert report.rows == 23

    def test_the_current_month_is_kept(self):
        kept, _ = drop_future_periods(_matrix(last="2026-12"), today=TODAY)
        assert pd.Period("2026-12", "M") in kept.index

    def test_the_report_names_what_it_dropped(self):
        ts = _matrix()
        _, report = drop_future_periods(ts, today=TODAY)
        future = ts.loc[ts.index > pd.Period("2026-12", "M")]
        assert report.qty == pytest.approx(future.to_numpy().sum())
        assert report.skus == 1                # SKU-B carried nothing
        assert report.examples == ["SKU-A"]
        text = report.summary()
        assert "FUTURE-DATED HISTORY" in text and "2027-01 → 2028-11" in text

    def test_a_clean_matrix_is_untouched(self):
        ts = _matrix(last="2026-11")
        kept, report = drop_future_periods(ts, today=TODAY)
        assert kept is ts
        assert not report.dropped and report.summary() == ""

    def test_a_datetime_index_is_read_too(self):
        ts = _matrix().to_timestamp()
        kept, report = drop_future_periods(ts, today=TODAY)
        assert kept.index.max() == pd.Timestamp("2026-12-01") and report.rows == 23

    def test_nothing_in_nothing_out(self):
        assert drop_future_periods(None, today=TODAY)[0] is None


def _sales(dates):
    return pd.DataFrame({"sku": [f"SKU-{i % 2}" for i in range(len(dates))],
                         "qty": 100.0, "demand_date": pd.to_datetime(dates)})


class TestSalesLinesDatedAfterTodayAreDropped:

    def test_future_lines_go_and_are_counted(self):
        sales = _sales(["2026-11-30", "2026-12-18", "2026-12-19", "2028-03-01"])
        kept, report = drop_future_sales(sales, today=TODAY)
        assert list(kept["demand_date"].dt.strftime("%Y-%m-%d")) == ["2026-11-30",
                                                                     "2026-12-18"]
        assert report.rows == 2 and report.qty == 200
        assert report.periods == ["2026-12", "2028-03"]
        assert "demand_date" in report.source

    def test_raw_date_columns_are_used_before_the_reader_runs(self):
        sales = _sales(["2026-01-01", "2027-06-01"]).rename(
            columns={"demand_date": "ship_date"})
        kept, report = drop_future_sales(sales, today=TODAY)
        assert len(kept) == 1 and report.rows == 1

    def test_timezone_aware_dates(self):
        sales = _sales(["2026-01-01", "2027-06-01"])
        sales["demand_date"] = sales["demand_date"].dt.tz_localize("UTC")
        kept, report = drop_future_sales(sales, today=TODAY)
        assert len(kept) == 1 and report.rows == 1

    def test_no_date_column_is_a_no_op(self):
        sales = pd.DataFrame({"sku": ["A"], "qty": [1.0]})
        kept, report = drop_future_sales(sales, today=TODAY)
        assert kept is sales and not report.dropped


class TestTheRunIsNotAnchoredInTheFuture:

    def test_a_future_date_does_not_become_now(self):
        real = date.today() - timedelta(days=10)
        sales = _sales([real, date.today() + timedelta(days=700)])
        as_of, stale = latest_observed_date(sales)
        assert as_of == real and stale == 10

    def test_only_future_dates_means_no_anchor(self):
        sales = _sales([date.today() + timedelta(days=30)])
        assert latest_observed_date(sales) == (None, 0)


class TestThePipelineDropsThemBeforeAnythingReadsThem:

    def test_future_sales_do_not_reach_the_series_or_the_anchor(self, tmp_path):
        from inventory_planning.orchestrator import InventoryPlanner

        root = Path(__file__).parents[1]
        planner = InventoryPlanner(config_dir=root / "config", output_dir=tmp_path / "out",
                                   interactive=False, store_root=tmp_path / "store")
        sample = root / "sample_data"
        sales, _ = planner.load_sales_history(sample / "sales_history.csv")
        po_hist, _ = planner.load_po_history(sample / "po_history.csv")
        open_so, _ = planner.load_open_so(sample / "open_so.csv")
        open_po, _ = planner.load_open_po(sample / "open_po.csv")
        inventory, _ = planner.load_inventory(sample / "inventory.csv")

        # Two years of a smooth "forecast" appended as if it were history.
        template = sales.iloc[[0]]
        future = pd.concat([template.assign(
            demand_date=pd.Timestamp(date.today()) + pd.DateOffset(months=m),
            ship_date=pd.Timestamp(date.today()) + pd.DateOffset(months=m),
            order_date=pd.Timestamp(date.today()) + pd.DateOffset(months=m),
            qty=5000.0) for m in range(2, 26)], ignore_index=True)
        with_forecast = pd.concat([sales, future], ignore_index=True)

        results = planner.run_planning(with_forecast, po_hist, open_so, open_po, inventory)

        reports = results["future_dated"]
        assert len(reports) == 1 and reports[0].rows == 24
        this_month = pd.Period(date.today(), "M")
        assert results["time_series"].index.max() <= this_month
        assert results["as_of"] is None or results["as_of"] <= date.today()
