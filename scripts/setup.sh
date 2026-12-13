#!/usr/bin/env bash
# Build the inventory-planning environment on macOS/Linux and prove it works.
#
#   bash scripts/setup.sh                # latest pandas
#   bash scripts/setup.sh --pandas2      # match production (pandas 2.x)
#   bash scripts/setup.sh --skip-tests --skip-sample
#
# Same steps as scripts/setup.ps1: Python >= 3.11, .venv, install with dev+api extras,
# run the tests, plan sample_data in its own "sample" tenant.
set -euo pipefail

pandas2=0; skip_tests=0; skip_sample=0
for arg in "$@"; do
  case "$arg" in
    --pandas2) pandas2=1 ;;
    --skip-tests) skip_tests=1 ;;
    --skip-sample) skip_sample=1 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

repo="$(cd "$(dirname "$0")/.." && pwd)"
cd "$repo"
echo "== inventory-planning setup in $repo"

py=""
# An existing .venv on a good version is reused; otherwise look for an interpreter.
for c in .venv/bin/python python3.12 python3.13 python3.11 python3; do
  if command -v "$c" >/dev/null 2>&1 && \
     "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
    py="$c"; break
  fi
done
[ -n "$py" ] || { echo "No Python >= 3.11 found." >&2; exit 1; }
echo "-- using: $py"

[ -x .venv/bin/python ] || "$py" -m venv .venv
# A venv made by uv carries no pip.
.venv/bin/python -m pip --version >/dev/null 2>&1 || .venv/bin/python -m ensurepip --upgrade >/dev/null
.venv/bin/python -m pip install --upgrade pip --quiet
[ "$pandas2" = 1 ] && .venv/bin/python -m pip install "pandas>=2.0,<3" --quiet
.venv/bin/python -m pip install -e ".[dev,api]" --quiet
.venv/bin/python -c "import sys, pandas; print('-- python', sys.version.split()[0], '| pandas', pandas.__version__)"

if [ "$skip_tests" = 0 ]; then
  echo "-- running tests"
  .venv/bin/python -m pytest tests -q -p no:cacheprovider
fi

if [ "$skip_sample" = 0 ]; then
  log="${TMPDIR:-/tmp}/inventory-planning-sample.log"
  echo "-- planning sample_data in tenant 'sample'"
  .venv/bin/inventory-plan --setup --tenant sample >/dev/null
  .venv/bin/inventory-plan sample_data --tenant sample --no-interactive >"$log" 2>&1
  grep -E "Outputs saved to|KPI review saved" "$log" | sed 's/^ *//'
  echo "-- full console log: $log"
  echo "   (an 'extract_staleness' warning is expected: the sample data is from 2024)"
fi
echo "== done"
