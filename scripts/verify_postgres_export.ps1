# Verify Postgres export for AML simulator
# Usage: powershell -ExecutionPolicy Bypass -File .\scripts\verify_postgres_export.ps1 -ConnectionString "postgresql://aml_user:****@localhost:5432/aml_sim"
param(
    [Parameter(Mandatory=$true)]
    [string]$ConnectionString,

    [string]$Schema = "public",

    [int]$Seed = 42,

    [int]$PopulationSize = 100,

    [int]$Days = 7,

    [int]$TargetTransactions = 1000
)

function Fail($msg){
    Write-Error $msg
    exit 1
}

Write-Host "Verifying prerequisites..."
# Check psql availability
$psql = Get-Command psql -ErrorAction SilentlyContinue
if (-not $psql){
    Write-Warning "psql not found in PATH. The script will still attempt Python-based verification but psql checks are skipped."
}

# Check python availability
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py){
    Fail "python is not available in PATH. Install Python 3.8+ and ensure it's on PATH."
}

Write-Host "Creating a temporary deterministic simulation..."
$repoRoot = Split-Path -Parent $PSScriptRoot
$configDir = Join-Path $repoRoot "config"
$outputsDir = Join-Path $repoRoot "outputs"

# Ensure config directory exists
if (-not (Test-Path $configDir)){
    New-Item -ItemType Directory -Path $configDir -Force | Out-Null
}

# Create a temp config from the canonical config, using a small population and fixed seed
$tempCfg = Join-Path $configDir "temp_simulation_for_verify.yaml"
$configScript = @'
import os
from pathlib import Path
import yaml

repo_root = Path(os.environ["SBS_REPO_ROOT"])
cfg = yaml.safe_load((repo_root / "config" / "simulation.yaml").read_text(encoding="utf-8"))
cfg["simulation"].update({
    "seed": int(os.environ["SBS_SEED"]),
    "days": int(os.environ["SBS_DAYS"]),
    "customers": int(os.environ["SBS_CUSTOMERS"]),
    "accounts": int(os.environ["SBS_ACCOUNTS"]),
    "companies": int(os.environ["SBS_COMPANIES"]),
    "merchants": int(os.environ["SBS_MERCHANTS"]),
    "devices": int(os.environ["SBS_DEVICES"]),
    "ips": int(os.environ["SBS_IPS"]),
    "beneficiaries": int(os.environ["SBS_BENEFICIARIES"]),
    "target_transactions": int(os.environ["SBS_TARGET_TRANSACTIONS"]),
})
cfg["storage"] = {
    "postgres": {
        "enabled": True,
        "uri": os.environ["SBS_POSTGRES_URI"],
        "schema": os.environ["SBS_POSTGRES_SCHEMA"],
        "if_exists": "replace",
    },
    "neo4j": {"enabled": False},
}
Path(os.environ["SBS_TEMP_CONFIG"]).write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
'@
$configScriptPath = Join-Path $env:TEMP "aml_sim_verify_config.py"
$configScript | Out-File -FilePath $configScriptPath -Encoding utf8
$env:SBS_REPO_ROOT = $repoRoot
$env:SBS_SEED = $Seed
$env:SBS_DAYS = $Days
$env:SBS_CUSTOMERS = $PopulationSize
$env:SBS_ACCOUNTS = [int]($PopulationSize * 1.2)
$env:SBS_COMPANIES = [int]($PopulationSize * 0.15)
$env:SBS_MERCHANTS = [int]($PopulationSize * 0.5)
$env:SBS_DEVICES = [int]($PopulationSize * 0.7)
$env:SBS_IPS = [int]($PopulationSize * 0.5)
$env:SBS_BENEFICIARIES = [int]($PopulationSize * 1.8)
$env:SBS_TARGET_TRANSACTIONS = $TargetTransactions
$env:SBS_POSTGRES_URI = $ConnectionString
$env:SBS_POSTGRES_SCHEMA = $Schema
$env:SBS_TEMP_CONFIG = $tempCfg
& python $configScriptPath
if ($LASTEXITCODE -ne 0) {
    Fail "Unable to create temporary verification config."
}

# Run simulation
Write-Host "Running simulator (this may take a short while)..."
Push-Location $repoRoot
$simPy = @'
import sys
sys.path.insert(0, '.')
from aml_simulator.simulator import AMLSimulator
sim = AMLSimulator('config/temp_simulation_for_verify.yaml')
out = sim.run('outputs')
print(out)
'@
$simScript = Join-Path $env:TEMP "aml_sim_verify.py"
$simPy | Out-File -FilePath $simScript -Encoding utf8
python $simScript 2>&1 | Write-Host
if ($LASTEXITCODE -ne 0) {
    Fail "Simulation failed; PostgreSQL verification was not run."
}
Pop-Location

# Check outputs
$latest = Get-ChildItem (Join-Path $outputsDir "*") -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $latest){
    Fail "No simulation outputs found in $outputsDir"
}
Write-Host "Simulation output folder: $($latest.Name)"

# Run exporter verification queries via python to avoid exposing pwds
Write-Host "Verifying row counts in Postgres (customers, accounts, transactions, devices, beneficiaries, criminal_scenarios)..."
$checkPyTemplate = @'
import os
from sqlalchemy import create_engine, text
import sys
conn = os.environ["SBS_POSTGRES_URI"]
engine = create_engine(conn)
with engine.connect() as c:
    ok = True
    for t in ['customers','accounts','transactions','devices','beneficiaries','criminal_scenarios']:
        try:
            r = c.execute(text(f'SELECT COUNT(*) FROM public."{t}"'))
            cnt = r.scalar()
            print(f"{t}:{cnt}")
            if cnt == 0:
                ok = False
        except Exception as e:
            print(f"{t}:ERROR:{e}")
            ok = False
    sys.exit(0 if ok else 2)
'@

$env:SBS_POSTGRES_URI = $ConnectionString
$tmpPy = Join-Path $env:TEMP "aml_verify_check.py"
$checkPyTemplate | Out-File -FilePath $tmpPy -Encoding utf8

$proc = Start-Process -FilePath python -ArgumentList $tmpPy -NoNewWindow -Wait -PassThru
if ($proc.ExitCode -eq 0){
    Write-Host "SUCCESS: Postgres export verification passed. Key tables contain rows." -ForegroundColor Green
    # cleanup temp files
    Remove-Item $tempCfg -ErrorAction SilentlyContinue
    Remove-Item $tmpPy -ErrorAction SilentlyContinue
    Remove-Item $simScript -ErrorAction SilentlyContinue
    Remove-Item $configScriptPath -ErrorAction SilentlyContinue
    exit 0
}else{
    Write-Error "FAILURE: Postgres verification failed (exit code $($proc.ExitCode)). Inspect logs and DB state."
    exit 2
}
