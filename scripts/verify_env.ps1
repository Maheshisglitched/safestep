$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
    $Py = Join-Path $Root ".venv\Scripts\python.exe"
    if (-not (Test-Path $Py)) { $Py = "python" }
    & $Py --version
    & $Py -m pytest
    if ($LASTEXITCODE -ne 0) { throw "Test suite failed" }
    & $Py -m ruff check .
    if ($LASTEXITCODE -ne 0) { throw "Lint failed. For a missing ruff module, install ruff with python -m pip install ruff." }
} finally { Pop-Location }
