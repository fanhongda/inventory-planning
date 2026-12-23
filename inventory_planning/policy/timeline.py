"""
One day-by-day supply timeline per SKU, shared by every "when does it run out" figure.

The forward-risk figures used to be built from three totals and one date: stock minus
the whole order book, divided by the run rate, extended only if the *earliest* inbound
PO landed before the shelf emptied. Each simplification failed in a direction that
mattered:

  * the order book was taken off the shelf and then the full forecast was counted on
    top, so the same customer demand was lost twice;
  * a PO arriving one day after the stockout counted for nothing for the rest of the
    lead time, so a delivery that ended the shortage early in the window was reported
    as the whole window of lost sales;
  * the *earliest* line decided for all of them: a small past-due line made every unit
    on order count as arriving today, and the SKU disappeared from the risk list
    while its real delivery was far out;
  * an undated open PO was invisible, though the planning run dates it from its order
    date and the lead time.

Here each SKU is walked a day at a time across its own lead time:

    demand_through(t) = combine(forecast_through(t), order_book_due_through(t))
    supply_through(t) = on_hand + inbound landing on or before t
    short(t)          = demand_through(t) − supply_through(t)

`combine` follows the run's `demand_basis`, the same switch the purchase recommender
uses: under forecast consumption (the default) the order book *is* part of the forecast
and the larger of the two is the demand; under the additive basis they are summed.

The figures read straight off the walk:

    days_to_stockout   the last day the shelf covers demand
    qty_short          the deepest shortfall inside the window — the demand that cannot
                       be served on time before an order placed today could land
    days_short         how many days of the window the shelf is bare
    recovers_day       the first day an inbound delivery brings it back

Past-due POs are not counted as arriving. Whether they land tomorrow or next month is
exactly what is unknown about them; counting them as stock today is how a late order
hid a stockout. They are reported beside the walk instead, as the reason to chase.
Safety stock is not subtracted: it is there to be sold from.
"""

from __future__ import annotations

from datetime import date
from typing import Dict, Optional

import numpy as np
import pandas as pd

DEMAND_BASIS_CONSUMPTION = "forecast_consumption"
DEMAND_BASIS_MAX = "max_forecast_backlog"
DEMAND_BASIS_ADDITIVE = "forecast_plus_backlog"

# Inbound line status.
DATED = "dated"
ESTIMATED = "estimated"        # no committed date; order date + lead time
PAST_DUE = "past_due"
UNDATED = "undated"            # neither a date nor an order date to estimate from

# Per-SKU cover verdict, as the report shows it.
COVER_OK = "covered"
COVER_LATE = "too late"
COVER_PAST_DUE = "past due"
COVER_NONE = "none"

_DELIVERY_COLS = ("committed_delivery", "estimated_delivery", "eta")
_ORDER_DATE_COLS = ("order_date", "po_date")
_SO_DUE_COLS = ("customer_request_date", "promise_date", "requested_date", "due_date")


def _days_from(series: pd.Series, as_of: date) -> pd.Series:
    stamps = pd.to_datetime(series, errors="coerce")
    if getattr(stamps.dt, "tz", None) is not None:
        stamps = stamps.dt.tz_localize(None)
    return (stamps - pd.Timestamp(as_of)).dt.days


def inbound_lines(open_po: Optional[pd.DataFrame], as_of: date,
                  lead_time_by_sku: Optional[Dict[str, float]] = None) -> pd.DataFrame:
    """Every open PO line with the day it lands and how that day is known."""
    cols = ["sku", "po_number", "qty", "day", "status"]
    if open_po is None or not len(open_po) or "sku" not in open_po.columns:
        return pd.DataFrame(columns=cols)
    qty_col = next((c for c in ("open_qty", "order_qty") if c in open_po.columns), None)
    if qty_col is None:
        return pd.DataFrame(columns=cols)

    out = pd.DataFrame({
        "sku": open_po["sku"].values,
        "po_number": (open_po["po_number"].values if "po_number" in open_po.columns
                      else pd.Series([None] * len(open_po)).values),
        "qty": pd.to_numeric(open_po[qty_col], errors="coerce").fillna(0.0).values,
    })
    day = pd.Series(np.nan, index=out.index)
    status = pd.Series(UNDATED, index=out.index, dtype="object")

    date_col = next((c for c in _DELIVERY_COLS if c in open_po.columns), None)
    if date_col is not None:
        committed = _days_from(open_po[date_col], as_of).reset_index(drop=True)
        day = committed.astype("float64")
        status[committed.notna()] = DATED

    # An undated line is dated the way the planning run dates it: order date plus the
    # SKU's lead time. Without this the line is invisible to the walk.
    order_col = next((c for c in _ORDER_DATE_COLS if c in open_po.columns), None)
    if order_col is not None and lead_time_by_sku:
        missing = day.isna()
        if missing.any():
            ordered = _days_from(open_po[order_col], as_of).reset_index(drop=True)
            lead = out["sku"].map(lead_time_by_sku).astype("float64")
            estimate = ordered + lead
            fill = missing & estimate.notna()
            day[fill] = estimate[fill]
            status[fill] = ESTIMATED

    status[day.notna() & (day < 0)] = PAST_DUE
    out["day"] = day
    out["status"] = status
    return out[out["qty"] > 0].reset_index(drop=True)


def backlog_lines(open_so: Optional[pd.DataFrame], as_of: date) -> pd.DataFrame:
    """Open customer order quantity by the day it is due. Undated or overdue is day 0."""
    cols = ["sku", "qty", "day"]
    if open_so is None or not len(open_so) or "sku" not in open_so.columns:
        return pd.DataFrame(columns=cols)
    if "open_qty" not in open_so.columns:
        return pd.DataFrame(columns=cols)
    out = pd.DataFrame({
        "sku": open_so["sku"].values,
        "qty": pd.to_numeric(open_so["open_qty"], errors="coerce").fillna(0.0).values,
    })
    due_col = next((c for c in _SO_DUE_COLS if c in open_so.columns), None)
    if due_col is not None:
        out["day"] = _days_from(open_so[due_col], as_of).reset_index(drop=True) \
            .fillna(0).clip(lower=0).values
    else:
        out["day"] = 0
    return out[out["qty"] > 0].reset_index(drop=True)


def project(skus: pd.DataFrame, inbound: pd.DataFrame, backlog: pd.DataFrame,
            demand_basis: str = DEMAND_BASIS_CONSUMPTION) -> pd.DataFrame:
    """
    Walk each SKU across its window.

    `skus` carries sku, on_hand, daily_demand, horizon_days. Returns one row per SKU
    with the timeline figures; a SKU never short has qty_short 0.
    """
    in_by = {k: g for k, g in inbound.groupby("sku")} if len(inbound) else {}
    so_by = {k: g for k, g in backlog.groupby("sku")} if len(backlog) else {}
    additive = demand_basis == DEMAND_BASIS_ADDITIVE

    rows = []
    for rec in skus[["sku", "on_hand", "daily_demand", "horizon_days"]].itertuples(index=False):
        sku, stock, rate, horizon = rec
        h = int(np.ceil(max(float(horizon), 0.0)))
        t = np.arange(h + 1, dtype="float64")

        forecast = float(rate) * np.minimum(t, float(horizon))
        book = np.zeros(h + 1)
        so = so_by.get(sku)
        if so is not None:
            due = so["day"].to_numpy(dtype="float64")
            qty = so["qty"].to_numpy(dtype="float64")
            inside = due <= h
            np.add.at(book, due[inside].astype(int), qty[inside])
            book = np.cumsum(book)
        demand = forecast + book if additive else np.maximum(forecast, book)

        arriving = np.zeros(h + 1)
        first_arrival = np.nan
        past_due_qty = undated_qty = 0.0
        po = in_by.get(sku)
        if po is not None:
            past_due_qty = float(po.loc[po["status"] == PAST_DUE, "qty"].sum())
            undated_qty = float(po.loc[po["status"] == UNDATED, "qty"].sum())
            live = po[po["status"].isin([DATED, ESTIMATED])]
            in_window = live[live["day"] <= h]
            if len(in_window):
                np.add.at(arriving, in_window["day"].to_numpy(dtype=int),
                          in_window["qty"].to_numpy(dtype="float64"))
                first_arrival = float(in_window["day"].min())
        supply = float(stock) + np.cumsum(arriving)

        short = demand - supply
        bare = short > 1e-9
        if bare.any():
            first_bare = int(np.argmax(bare))
            days_to_stockout = max(first_bare - 1, 0)
            after = np.where(~bare[first_bare:])[0]
            recovers = float(first_bare + after[0]) if len(after) else np.nan
            qty_short = float(short.max())
            days_short = int(bare.sum())
        else:
            days_to_stockout, recovers, qty_short, days_short = h, np.nan, 0.0, 0

        if not bare.any():
            cover = COVER_OK
        elif np.isfinite(first_arrival) and first_arrival > days_to_stockout:
            cover = COVER_LATE
        elif past_due_qty > 0:
            cover = COVER_PAST_DUE
        else:
            cover = COVER_NONE

        rows.append({
            "sku": sku, "days_to_stockout": float(days_to_stockout),
            "qty_short": qty_short, "days_short": days_short,
            "recovers_day": recovers, "inbound_day": first_arrival,
            "inbound_past_due_qty": past_due_qty, "inbound_undated_qty": undated_qty,
            "backlog_in_window": float(book[-1]) if len(book) else 0.0,
            "cover": cover,
        })
    return pd.DataFrame(rows)
