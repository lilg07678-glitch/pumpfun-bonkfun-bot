$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
  throw "Install Python 3.12 from python.org or: winget install --exact --id Python.Python.3.12"
}
& py -3.12 --version
if ($LASTEXITCODE -ne 0) { throw "Python 3.12 required." }
if (-not (Test-Path ".qbk-tools-win\Scripts\python.exe")) {
  & py -3.12 -m venv .qbk-tools-win
  if ($LASTEXITCODE -ne 0) { throw "Bootstrap venv failed." }
}
& .\.qbk-tools-win\Scripts\python.exe -m pip install uv
if ($LASTEXITCODE -ne 0) { throw "uv install failed." }
& .\.qbk-tools-win\Scripts\uv.exe sync --locked --no-dev --python 3.12
if ($LASTEXITCODE -ne 0) { throw "Locked dependency install failed." }
& .\.venv\Scripts\python.exe qbk\test_qbk_paper.py
if ($LASTEXITCODE -ne 0) { throw "Paper tests failed." }
& .\.venv\Scripts\python.exe qbk_lab\test_worker.py
if ($LASTEXITCODE -ne 0) { throw "Worker tests failed." }
Write-Host "Setup completed. Run START_PAPER.cmd. Research Lab: use WSL2 and Docker."
