# Verify Postgres export for AML simulator
# Usage: powershell -ExecutionPolicy Bypass -File .\scripts\verify_postgres_export.ps1 -ConnectionString "postgresql://aml_user:****@localhost:5432/aml_sim"
param(
    [Parameter(Mandatory=$true)]
    [string]$ConnectionString,

    [string]$Schema = "public",

    [int]$Seed = 42,

    [int]$PopulationSize = 100,

    [int]$Days = 7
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
$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Definition
Push-Location $repoRoot

# Create a temp config that uses a small population and fixed seed
$tempCfg = Join-Path $repoRoot "config/temp_simulation_for_verify.yaml"
@"
simulation:
  seed: $Seed
  days: $Days
  target_transactions: 1000
  population_size: $PopulationSize
storage:
  postgres:
    enabled: true
    uri: "$ConnectionString"
    schema: "$Schema"
    if_exists: replace
"@ | Out-File -FilePath $tempCfg -Encoding utf8

# Run simulation
Write-Host "Running simulator (this may take a short while)..."
try{
    python -m aml_simulator.main -c $tempCfg 2>&1 | Write-Host
}catch{
    # try fallback: instantiate simulator with config path
    python - <<'PY'
from aml_simulator.simulator import AMLSimulator
sim = AMLSimulator('config/temp_simulation_for_verify.yaml')
out = sim.run('outputs')
print(out)
PY
}

# Check outputs
$latest = Get-ChildItem outputs | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $latest){
    Fail "No simulation outputs found in outputs/"
}
Write-Host "Simulation output folder: $($latest.Name)"

# Run exporter verification queries via python to avoid exposing pwds
Write-Host "Verifying row counts in Postgres (customers, accounts, transactions, devices, beneficiaries, criminal_scenarios)..."
$checkPy = @'
from sqlalchemy import create_engine, text
import sys
conn = r"{0}"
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
'@ -f $ConnectionString

$tmpPy = Join-Path $env:TEMP "aml_verify_check.py"
$checkPy | Out-File -FilePath $tmpPy -Encoding utf8

$proc = Start-Process -FilePath python -ArgumentList $tmpPy -NoNewWindow -Wait -PassThru
if ($proc.ExitCode -eq 0){
    Write-Host "SUCCESS: Postgres export verification passed. Key tables contain rows." -ForegroundColor Green
    # cleanup temp files
    Remove-Item $tempCfg -ErrorAction SilentlyContinue
    Remove-Item $tmpPy -ErrorAction SilentlyContinue
    Pop-Location
    exit 0
}else{
    Write-Error "FAILURE: Postgres verification failed (exit code $($proc.ExitCode)). Inspect logs and DB state."
    # keep temp files for debugging
    Pop-Location
    exit 2
}
