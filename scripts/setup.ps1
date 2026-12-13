<#
  Build the inventory-planning environment on Windows and prove it works.

    powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
    powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Pandas2      # match production
    powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -SkipTests

  Steps: find Python >= 3.11, create .venv, install the package with the dev and api
  extras, run the test suite, then plan the synthetic sample_data in its own "sample"
  tenant so nothing lands in the default store beside real history.

  ASCII only on purpose: Windows PowerShell 5.1 reads a BOM-less script in the system
  codepage, and a non-ASCII character in it can break parsing.
#>
param(
    [switch]$Pandas2,
    [switch]$SkipTests,
    [switch]$SkipSample,
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
Write-Host "== inventory-planning setup in $repo" -ForegroundColor Cyan

function Test-PyVersion([string[]]$cmd) {
    try {
        $exe = $cmd[0]
        $rest = @()
        if ($cmd.Length -gt 1) { $rest = $cmd[1..($cmd.Length - 1)] }
        $v = & $exe @rest -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if (-not $v) { return $false }
        $parts = $v.Trim().Split(".")
        return ([int]$parts[0] -eq 3 -and [int]$parts[1] -ge 11)
    } catch { return $false }
}

# 1. Python >= 3.11
$pyCmd = $null
$existingVenv = Join-Path $repo ".venv\Scripts\python.exe"
if ($Python) {
    $pyCmd = $Python.Split(" ")
} else {
    # An existing .venv on a good version is reused; otherwise look for an interpreter.
    foreach ($candidate in @(@($existingVenv), @("py", "-3.12"), @("py", "-3.13"), @("py", "-3.11"), @("python"))) {
        if (Test-PyVersion $candidate) { $pyCmd = $candidate; break }
    }
}
if (-not $pyCmd -or -not (Test-PyVersion $pyCmd)) {
    Write-Host "No Python >= 3.11 found. Install Python 3.12 from python.org (tick 'Add to PATH'), then re-run." -ForegroundColor Red
    exit 1
}
$pyRest = @()
if ($pyCmd.Length -gt 1) { $pyRest = $pyCmd[1..($pyCmd.Length - 1)] }
Write-Host "-- using: $($pyCmd -join ' ')"

# 2. virtual environment
$venvPy = Join-Path $repo ".venv\Scripts\python.exe"
if ((Test-Path $venvPy) -and -not (Test-PyVersion @($venvPy))) {
    Write-Host ".venv exists but runs Python < 3.11. Delete the .venv folder and re-run." -ForegroundColor Red
    exit 1
}
if (-not (Test-Path $venvPy)) {
    Write-Host "-- creating .venv"
    & $pyCmd[0] @pyRest -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "venv creation failed" }
}

# 3. install
Write-Host "-- installing package (dev + api extras)"
& $venvPy -m pip install --upgrade pip --quiet
if ($Pandas2) {
    & $venvPy -m pip install "pandas>=2.0,<3" --quiet
    if ($LASTEXITCODE -ne 0) { throw "pandas 2 install failed" }
}
& $venvPy -m pip install -e ".[dev,api]" --quiet
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
& $venvPy -c "import sys, pandas; print('-- python', sys.version.split()[0], '| pandas', pandas.__version__)"

# 4. tests
if (-not $SkipTests) {
    Write-Host "-- running tests (about a minute)"
    & $venvPy -m pytest tests -q -p no:cacheprovider
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Tests failed. Note the pandas version above and the failing test names." -ForegroundColor Red
        exit 1
    }
}

# 5. sample run, isolated in the 'sample' tenant
if (-not $SkipSample) {
    $plan = Join-Path $repo ".venv\Scripts\inventory-plan.exe"
    Write-Host "-- planning sample_data in tenant 'sample'"
    # Redirected output is encoded in the system codepage unless told otherwise, and the
    # run prints symbols (check marks, warning signs) that cp1252/GBK cannot encode.
    $env:PYTHONUTF8 = "1"
    # Windows PowerShell 5.1 turns a redirected native stderr line into an error record,
    # which "Stop" would treat as fatal; the exit code is what decides here.
    $ErrorActionPreference = "Continue"
    & $plan --setup --tenant sample | Out-Null
    $log = Join-Path $env:TEMP "inventory-planning-sample.log"
    & $plan sample_data --tenant sample --no-interactive *> $log
    $ErrorActionPreference = "Stop"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Sample run failed - see $log" -ForegroundColor Red
        exit 1
    }
    Select-String -Path $log -Pattern "Outputs saved to", "KPI review saved" | ForEach-Object { Write-Host $_.Line.Trim() }
    Write-Host "-- full console log: $log"
    Write-Host "   (an 'extract_staleness' warning is expected: the sample data is from 2024)"
}

Write-Host "== done. In VS Code: Ctrl+Shift+P > 'Python: Select Interpreter' > .venv" -ForegroundColor Green
