"""
History cannot be dated after today.

A demand matrix exported from a planning system often carries the system's own forecast
in the columns after the last actual month, under the same kind of header. Nothing in a
header like `2027-03` says it is a forecast, so the reader took two years of a smooth
forecast as sales. Everything built on the newest twelve months then measured that
forecast rather than demand: a coefficient of variation of 0.03 on an item whose real
months swing by a factor of four, a backtest scoring one forecast against another at 3%
MAPE, a safety stock with almost no demand term, and an S&IOP horizon starting two years
from now.

So a period whose first day is after today is not history, whatever the file calls it.
It is dropped before anything reads the series, and the drop is printed with the
periods, the SKUs and the quantity, so the planner can see what the file was carrying.
The current month is kept: it is real, if incomplete, and judging a partial month is the
demand gate's job, not this one's.

"Today" is the clock, deliberately. The run's `as_of` is derived from the newest date in
the data, which is the very thing a future-dated row corrupts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional, Tuple

import pandas as pd

# Sales rows are dated by `demand_date` once the reader has run; the raw columns stand in
# where it has not.
_SALES_DATE_COLUMNS = ("demand_date", "ship_date", "order_date")


@dataclass
class FutureDateReport:
    """What was dropped, and from where."""

    source: str
    cutoff: date
    periods: List[str] = field(default_factory=list)
    rows: int = 0
    skus: int = 0
    qty: float = 0.0
    examples: List[str] = field(default_factory=list)

    @property
    def dropped(self) -> bool:
        return bool(self.rows or self.periods)

    def summary(self) -> str:
        if not self.dropped:
            return ""
        span = (f"{self.periods[0]} → {self.periods[-1]}" if len(self.periods) > 1
                else (self.periods[0] if self.periods else "?"))
        unit = f"{len(self.periods)} period(s)" if self.periods else f"{self.rows:,} row(s)"
        lines = [
            f"  ⚠ FUTURE-DATED HISTORY in {self.source}: {unit} after today "
            f"({self.cutoff}) dropped — {span}, {self.skus:,} SKU(s), "
            f"{self.qty:,.0f} units.",
            "    History cannot be dated after today. These are most likely forecast "
            "columns exported alongside the actuals; remove them from the file to "
            "silence this.",
        ]
        if self.examples:
            lines.append(f"    e.g. {', '.join(self.examples)}")
        return "\n".join(lines)


def _cutoff(today: Optional[date]) -> date:
    return today or date.today()


def _period_start(index: pd.Index) -> pd.Series:
    if isinstance(index, pd.PeriodIndex):
        return pd.Series(index.start_time, index=index)
    starts = []
    for value in index:
        if isinstance(value, pd.Period):
            starts.append(value.start_time)
        else:
            starts.append(pd.to_datetime(value, errors="coerce"))
    return pd.Series(starts, index=index)


def drop_future_periods(
    ts: pd.DataFrame, source: str = "demand time series", today: Optional[date] = None,
) -> Tuple[pd.DataFrame, FutureDateReport]:
    """Drop rows of a period × SKU series whose period starts after today."""
    cutoff = _cutoff(today)
    report = FutureDateReport(source=source, cutoff=cutoff)
    if ts is None or not len(ts):
        return ts, report

    starts = _period_start(ts.index)
    future = (starts.dt.normalize() > pd.Timestamp(cutoff)).to_numpy()
    if not future.any():
        return ts, report

    dropped = ts.loc[future]
    numeric = dropped.apply(pd.to_numeric, errors="coerce").fillna(0)
    carrying = numeric.columns[(numeric != 0).any(axis=0)]
    report.periods = [str(p) for p in dropped.index]
    report.rows = int(future.sum())
    report.skus = int(len(carrying))
    report.qty = float(numeric.to_numpy().sum())
    report.examples = [str(s) for s in carrying[:5]]
    return ts.loc[~future], report


def drop_future_sales(
    sales: pd.DataFrame, source: str = "sales history", today: Optional[date] = None,
) -> Tuple[pd.DataFrame, FutureDateReport]:
    """Drop sales lines dated after today."""
    cutoff = _cutoff(today)
    report = FutureDateReport(source=source, cutoff=cutoff)
    if sales is None or not len(sales):
        return sales, report
    column = next((c for c in _SALES_DATE_COLUMNS if c in sales.columns), None)
    if column is None:
        return sales, report

    when = pd.to_datetime(sales[column], errors="coerce")
    if when.dt.tz is not None:
        when = when.dt.tz_localize(None)
    future = (when.dt.normalize() > pd.Timestamp(cutoff)).fillna(False).to_numpy()
    if not future.any():
        return sales, report

    dropped = sales.loc[future]
    report.rows = int(future.sum())
    report.periods = sorted({str(p) for p in when[future].dt.to_period("M")})
    if "sku" in dropped.columns:
        report.skus = int(dropped["sku"].nunique())
        report.examples = [str(s) for s in dropped["sku"].drop_duplicates().head(5)]
    if "qty" in dropped.columns:
        report.qty = float(pd.to_numeric(dropped["qty"], errors="coerce").fillna(0).sum())
    report.source = f"{source} ({column})"
    return sales.loc[~future], report
