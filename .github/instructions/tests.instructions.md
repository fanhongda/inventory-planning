---
applyTo: "tests/**"
description: Rules for writing and fixing tests in this repo
---

# Tests

- Run with `python -m pytest tests -q` from the repo root inside `.venv`.
- **pandas 2 and 3 both count.** Production runs pandas 2.x. A test fixed on one version
  is not fixed until it passes on the other; say which version you ran. Known traps:
  `NaT` stringification, `np.where` with `NaT`, datetime `ns` vs `us` resolution.
- **Fixtures are synthetic.** Never paste rows from a real ERP export, even truncated
  or "anonymised". Build the defect's *shape* with a helper (see `excel_mangled()` in
  `test_mixed_formats.py`). A fixture is only evidence if it looks like what
  `ingest.intake.load_sheets` produces — Excel read with `dtype=str`.
- **Assert the call site, not only the function.** Outputs and precedence rules here
  have repeatedly existed, been tested, and had no caller (`test_cli.py` counts `_review(`
  in `cli.main` for this reason).
- Never loosen a test or a threshold in `config/quality_gates.json` to make a failure
  go away; find out which invariant the failure is defending.
- Tests must not write into the default store or the repo; use `tmp_path`.
