# Assistant memory — lessons and settled decisions

What the assistants working on this repo have learned the hard way, written so that
**any** assistant (Claude Code, VS Code + Copilot) starts from the same place. Claude
Code keeps its own memory outside the repo; this file is the committed, de-identified
mirror of it. Each entry is a lesson that cost a wrong number or a wasted round trip.

**No customer data here** — same rule as `docs/devlog/`: describe the *shape* of what
was found, never material numbers, names, entity scopes or money figures.

Where to look for the rest of the record:

| File | Holds |
|---|---|
| `.github/copilot-instructions.md` | the invariants — each one a bug that produced confident wrong numbers |
| `.claude/skills/inventory-planning/SKILL.md` | the run workflow, step by step, and how to relay each output |
| `docs/devlog/YYYY-MM-DD.md` | per-session reasoning: rejected alternatives, dead ends, why a constant is what it is |
| `TODO.md` | what is done, what is next, what was found on the way |
| `AUDIT.md` | principles checked against code |
| `DATA_LAYER.md`, `INTERFACE.md`, `KNOWLEDGE_GRAPH.md` | design arguments for the store, the UI, the ontology |
| `git log` | what changed; commit messages here are written as findings and are worth reading |

---

## Working rules

**Real extracts never enter git.** Real ERP exports carry un-anonymised customer,
vendor and price data. Not as fixtures, not sampled, not truncated. Build fixtures
synthetically to reproduce the *shape* of a defect (`tests/test_mixed_formats.py ::
excel_mangled()` is the pattern). Use real files only for local verification and quote
aggregates, never rows.

**Production is pandas 2.x; development has run pandas 3.x.** They differ silently:
`NaT.astype(str)` → `"NaT"` vs `NaN`; `np.where` with `NaT` collapses to int64 on 2;
datetime resolution is `ns` on 2 and `us` on 3, so `.astype("int64")` on a date is out
by 1000×. Never route a date through an integer; prefer `Series.where`/`mask` over
`np.where`/`replace`. Before claiming a fix, run the suite under both — CI does the
matrix (3.11/3.12 × pandas 2/3), and `scripts/setup.ps1 -Pandas2` builds a pandas-2 venv.

**Two assistant documents describe one system.** `SKILL.md` (workflow) and
`.github/copilot-instructions.md` (invariants) must change together when an entry
point, invariant, run recipe or test count changes. The Copilot file is the one that
gets forgotten. The `.github/prompts/ip-*.prompt.md` files are thin entry points into
`SKILL.md`; keep them pointing at it rather than restating it.

**Read pasted bug reports literally.** A report naming `readers/` was once fixed in
`ingest/` because it was skimmed. Reports name real paths.

**Sample runs go in their own tenant.** `inventory-plan sample_data --tenant sample`.
Without `--tenant`, sample batches and snapshots land in the default store beside real
history.

## Defect shapes that recur

**Built but never wired.** The most frequent defect here is a capability that exists,
passes its own tests, and nothing calls: the KPI review had no caller for two months;
a precedence rule was unreachable because a header parser could not read `2026年1月`;
the README documented sixteen CSVs that had stopped being written. When adding an
output, a screen action or a precedence rule, grep for the call site and assert it in a
test. When a feature is reported "missing", check whether it is absent or unreachable.

**A fallback filled early prevents the real value.** A family guessed from the SKU
prefix *before* the master merge left no nulls, so the merge (`.where(notna)`) never
fired and a complete master column was discarded for every SKU. Resolve every source
first, fall back last, and tag the result (`*_source`). When adding a dimension, check
three places nothing connects: the contract, every frozen adapter, and the attribute
propagation list in `policy/assemble.py`.

**A frozen adapter is the whole column map.** Fields added to a contract later are
never picked up by an adapter frozen before. After growing a contract, update every
frozen adapter that could serve that doc_type and bump its `version`.

**Aggregate by value, never by mean.** DIOH by line = line stock value / line daily
COGS. Forecast error weighted by value. S&IOP gap: project per SKU, then sum — netting
first lets one item's surplus hide another's shortage. Gap is against safety stock, not
zero.

**Unit tests pass, real shapes fail.** Every new ingest capability gets one end-to-end
run on a real-shaped extract (locally, never committed). Several fatal defects in the
data-layer work were green in unit tests and found only end to end.

## Settled product decisions (do not re-open without the user)

- **Master data is required.** `item_dimension` and `product_dimension` are required
  *capabilities* (not `required: true` fields — that would halve the routing score of a
  master lacking the column and misroute it). Which master column is *the* product
  family is the user's 口径 decision; ask, never pick.
- **Quality gates: three severities by what the reader must do.** BLOCK only what a
  reader cannot see (a join matching almost nothing, an assertion failing on most
  rows). SEVERE leads every output with an `impacts` list including what is *not*
  affected. WARN is a count. A SKU missing from the master, or a master with no family
  column, does not block. Never reach for `allow_degraded` — it disables every gate.
- **A gate must not fire on normal data.** An inventory extract legitimately omits MTO
  and non-stocking items; `position_coverage` counts only SKUs that should be stocked
  and warns rather than blocks. A gate that fires on healthy data gets the whole
  mechanism switched off.
- **Forecast accuracy = published plan vs actuals**, ranked by money missed, with
  direction. Not the backtest, never an average. Earliest plan for a period wins. On a
  first run, say it cannot be measured yet.
- **S&OP loop.** The forecast goes out as a worksheet sales reviews (units and money,
  BU → product line → country) and comes back via `--sales-plan`. Blank = no change.
  σ stays the statistical model's. Customer-level segmentation was ruled out.
- **Segmentation sources.** BU and product line from the master (curated); country from
  sales history (a property of the sale). Country split is top-down so parts sum to the
  SKU total.
- **Outputs are one workbook** (`planning_<run>.xlsx`, Forecast / Parameters / Purchase
  / Inventory / S&IOP / How to read this) plus the HTML review. Do not glob for the old
  per-stage CSVs.
- **Data substrate.** Raw rows land losslessly in a Parquet store; DuckDB is an optional
  read layer holding no state. The store keeps canonical frames, not bridge-prepared
  ones (otherwise a changed FX rate changes yesterday's facts). The planning pipeline
  still reads files, not the store.

## Reconciling a figure with what the user knows

Establish which population each number covers **before** suspecting the arithmetic.
An ERP stock extract may cover the whole legal entity across business units and
thousands of materials with no demand; the plan covers only the SKUs with demand in
scope. Intake totals are whole-file; should-be and inventory-health totals are
plan-scoped. A stock file that carries an extended value and no unit price is fine —
`unit_cost` is derived as value / quantity per `contracts/inventory.yaml`.
