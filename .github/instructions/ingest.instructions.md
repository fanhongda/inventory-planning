---
applyTo: "inventory_planning/ingest/**,inventory_planning/readers/**,inventory_planning/schema.py,inventory_planning/ingest_bridge.py,config/declarations.yaml"
description: Rules for changing how exports are read, routed and mapped
---

# Editing the read path

- **A customer's column name or business rule is data, not code.** It goes in a
  contract alias (if true for every ERP), a declaration in `declarations.yaml`
  (reviewable, attributable), or a frozen adapter in the *local* store — never an `if`
  in Python, never a new adapter under `inventory_planning/ingest/adapters/` (that
  directory is the shipped, read-only half).
- **Two read paths must agree.** `ingest/` (contracts + adapters via `load_all`) is the
  one to change. `readers/` + `schema.py` is legacy and imports the contracts' rules; do
  not restate a contract rule in `schema.py`.
- **Never map `sku` to `Item`** on an SAP export — it is a line number in every module.
  A column holding 10, 20, 30 is refused as an item key on purpose.
- **Absence of a column is not evidence for a document type.** A content test that
  passes vacuously on a missing column misroutes files.
- **Growing a contract does not reach frozen adapters.** When you add a field, list the
  frozen adapters for that doc_type and say they need the mapping too.
- **Text I/O states `encoding="utf-8"`**; CSVs are written with `write_csv` (UTF-8 BOM),
  read by sniffing (`ingest/encoding.py`), never a codec ladder ending in latin-1.
- **Mixed date conventions in one column are repaired only on evidence**
  (`adapter.py::_parse_mixed_dates`); never pick one parser for the whole column.
- An implausible lead time discards the lead time, not the order row.
- Test fixtures are synthetic. Reproduce the shape of a real export; never commit one.
- After a change here, run an end-to-end `inventory-plan sample_data --tenant sample`
  as well as the unit tests — unit-green read-path changes have repeatedly failed end
  to end.
