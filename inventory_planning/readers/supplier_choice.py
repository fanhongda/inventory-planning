"""
Which supplier's lead time stands for a SKU — decided once, here.

`compute_supplier_lt` returns one row per SKU × supplier, and every stage that needs one
lead time per SKU has to pick a row. Each stage used to pick its own, and they did not
agree:

    policy/assemble.py          most receipts (`sample_count`)
    analytics/safety_stock.py   most orders if `order_count` existed — it never did —
                                otherwise the *shortest* lead time
    readers/open_po_reader.py   the shortest lead time, always

On a SKU bought mostly from one supplier at ten weeks, with a handful of receipts from
a second source at ten days, the parameters sheet said ten weeks while the safety stock,
the reorder point and every estimated open-PO arrival were built on ten days. The
position cleared a ten-day reorder point on stock alone, so the whole open PO was
recommended for push-out on a SKU the ten-week view showed short by two months of
demand.

The rule is the one `assemble` already stated: the supplier actually used most, not the
fastest. The fastest is the supplier most likely to be an occasional spot buy, and
choosing it flatters every downstream number in the same direction.
"""

from __future__ import annotations

import pandas as pd

# Volume first. `order_count` is preferred where an extract supplies it, then the
# receipt count `compute_supplier_lt` always carries. The rest only break ties, so the
# choice is deterministic: the more recently used supplier, then the slower lead time
# (the conservative reading of a genuine tie), then the supplier id.
_RANK = (("order_count", False), ("sample_count", False), ("last_po_date", False),
         ("wma_lead_time_days", False), ("supplier", True))


def choose_ordering_supplier(supplier_lt: pd.DataFrame) -> pd.DataFrame:
    """One row per SKU: the supplier row whose lead time the plan uses."""
    if supplier_lt is None or not len(supplier_lt) or "sku" not in supplier_lt.columns:
        return (supplier_lt.iloc[0:0] if supplier_lt is not None
                else pd.DataFrame(columns=["sku", "wma_lead_time_days"]))

    keys = [c for c, _ in _RANK if c in supplier_lt.columns]
    ascending = [asc for c, asc in _RANK if c in supplier_lt.columns]
    ranked = supplier_lt.sort_values(keys, ascending=ascending, kind="mergesort",
                                     na_position="last") if keys else supplier_lt
    return ranked.drop_duplicates("sku", keep="first").reset_index(drop=True)


def ordering_lead_time(supplier_lt: pd.DataFrame) -> pd.Series:
    """SKU → lead time days of the chosen supplier."""
    chosen = choose_ordering_supplier(supplier_lt)
    if not len(chosen) or "wma_lead_time_days" not in chosen.columns:
        return pd.Series(dtype="float64")
    return chosen.set_index("sku")["wma_lead_time_days"]
