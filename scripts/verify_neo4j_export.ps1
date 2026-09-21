# Verify Neo4j export for AML simulator
param(
    [Parameter(Mandatory = $true)]
    [string]$ConnectionUri,

    [Parameter(Mandatory = $true)]
    [string]$Username,

    [Parameter(Mandatory = $true)]
    [string]$Password,

    [string]$Database = "neo4j",

    [switch]$ClearGraph,

    [int]$Seed = 42,
    [int]$Days = 7,
    [int]$Customers = 60,
    [int]$Accounts = 80,
    [int]$Companies = 20,
    [int]$Devices = 40,
    [int]$Ips = 30,
    [int]$Beneficiaries = 90,
    [int]$TargetTransactions = 500
)

function Fail([string]$Message) {
    Write-Host "FAILURE: $Message" -ForegroundColor Red
    exit 1
}

$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    Fail "python is not available in PATH."
}

& python -c "import pandas, yaml" 2>$null
if ($LASTEXITCODE -ne 0) {
    Fail "Required Python packages are missing. Install pandas and PyYAML first."
}

& python -c "import neo4j" 2>$null
if ($LASTEXITCODE -ne 0) {
    Fail "The neo4j Python driver is missing. Install it with: pip install neo4j"
}

$repoRoot = Split-Path -Parent $PSScriptRoot
$tempPy = Join-Path $env:TEMP ("verify_neo4j_export_{0}.py" -f ([guid]::NewGuid().ToString("N")))

$pyScript = @'
import os
import sys
from pathlib import Path

repo_root = Path(os.environ["SBS_REPO_ROOT"])
sys.path.insert(0, str(repo_root))

import pandas as pd
import yaml
from neo4j import GraphDatabase

from aml_simulator.exporters.neo4j import export_to_neo4j
from aml_simulator.simulator import AMLSimulator


def fail(message: str) -> None:
    print(f"FAILURE: {message}")
    sys.exit(1)


cfg_path = repo_root / "config" / "simulation.yaml"
cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
cfg["simulation"]["seed"] = int(os.environ["SBS_SEED"])
cfg["simulation"]["days"] = int(os.environ["SBS_DAYS"])
cfg["simulation"]["customers"] = int(os.environ["SBS_CUSTOMERS"])
cfg["simulation"]["accounts"] = int(os.environ["SBS_ACCOUNTS"])
cfg["simulation"]["companies"] = int(os.environ["SBS_COMPANIES"])
cfg["simulation"]["devices"] = int(os.environ["SBS_DEVICES"])
cfg["simulation"]["ips"] = int(os.environ["SBS_IPS"])
cfg["simulation"]["beneficiaries"] = int(os.environ["SBS_BENEFICIARIES"])
cfg["simulation"]["target_transactions"] = int(os.environ["SBS_TARGET_TRANSACTIONS"])
cfg.setdefault("storage", {}).setdefault("postgres", {})["enabled"] = False
cfg.setdefault("storage", {}).setdefault("neo4j", {})["enabled"] = False

temp_cfg = repo_root / "config" / "temp_neo4j_verify.yaml"
temp_cfg.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")

try:
    sim = AMLSimulator(str(temp_cfg))
    output_dir = sim.run("outputs")
    print(f"Simulation output: {output_dir}")

    datasets = {}
    for name in [
        "customers",
        "accounts",
        "companies",
        "devices",
        "ip_addresses",
        "beneficiaries",
        "account_devices",
        "account_beneficiaries",
        "company_ownership",
        "transactions",
        "login_events",
    ]:
        path = output_dir / f"{name}.csv"
        if not path.exists():
            fail(f"Expected dataset CSV not found: {path}")
        datasets[name] = pd.read_csv(path)

    summary = export_to_neo4j(
        datasets,
        uri=os.environ["SBS_NEO4J_URI"],
        username=os.environ["SBS_NEO4J_USERNAME"],
        password=os.environ["SBS_NEO4J_PASSWORD"],
        database=os.environ.get("SBS_NEO4J_DATABASE") or None,
        clear_graph=os.environ.get("SBS_NEO4J_CLEAR_GRAPH") == "1",
    )
    if summary.warnings:
        for warning in summary.warnings:
            print(f"WARNING: {warning}")

    driver = GraphDatabase.driver(
        os.environ["SBS_NEO4J_URI"],
        auth=(os.environ["SBS_NEO4J_USERNAME"], os.environ["SBS_NEO4J_PASSWORD"]),
    )
    try:
        driver.verify_connectivity()
        labels = ["Customer", "Account", "Company", "Device", "Beneficiary", "IPAddress"]
        expected_relationships = [
            "OWNS",
            "USES",
            "TRANSFERS_TO",
            "LOGGED_IN_FROM",
            "REGISTERED_TO",
            "BENEFICIARY_OF",
            "DIRECTOR_OF",
        ]
        if (datasets["company_ownership"]["role"].astype(str).str.upper() == "PARTNER").any():
            expected_relationships.append("WORKS_FOR")

        with driver.session(database=os.environ.get("SBS_NEO4J_DATABASE") or None) as session:
            for label in labels:
                result = session.run(f"MATCH (n:{label}) RETURN count(n) AS c")
                count = result.single()["c"]
                print(f"{label}: {count}")
                if count <= 0:
                    fail(f"Expected nodes for label {label}")

            for rel_type in expected_relationships:
                result = session.run(f"MATCH ()-[r:{rel_type}]->() RETURN count(r) AS c")
                count = result.single()["c"]
                print(f"{rel_type}: {count}")
                if count <= 0:
                    fail(f"Expected relationships of type {rel_type}")

            leak_count = session.run(
                "MATCH ()-[r]->() WHERE r.scenario_id IS NOT NULL RETURN count(r) AS c"
            ).single()["c"]
            print(f"scenario_id leakage count: {leak_count}")
            if leak_count != 0:
                fail("Ground-truth scenario_id leaked into the observable graph")

    finally:
        driver.close()

    print("SUCCESS: Neo4j export verification passed.")
finally:
    try:
        temp_cfg.unlink()
    except Exception:
        pass
'@

$pyScript | Out-File -FilePath $tempPy -Encoding utf8

$env:SBS_REPO_ROOT = $repoRoot
$env:SBS_SEED = $Seed
$env:SBS_DAYS = $Days
$env:SBS_CUSTOMERS = $Customers
$env:SBS_ACCOUNTS = $Accounts
$env:SBS_COMPANIES = $Companies
$env:SBS_DEVICES = $Devices
$env:SBS_IPS = $Ips
$env:SBS_BENEFICIARIES = $Beneficiaries
$env:SBS_TARGET_TRANSACTIONS = $TargetTransactions
$env:SBS_NEO4J_URI = $ConnectionUri
$env:SBS_NEO4J_USERNAME = $Username
$env:SBS_NEO4J_PASSWORD = $Password
$env:SBS_NEO4J_DATABASE = $Database
$env:SBS_NEO4J_CLEAR_GRAPH = if ($ClearGraph.IsPresent) { "1" } else { "0" }

Push-Location $repoRoot
& python $tempPy
$exitCode = $LASTEXITCODE
Pop-Location

Remove-Item $tempPy -ErrorAction SilentlyContinue
Remove-Item Env:SBS_REPO_ROOT -ErrorAction SilentlyContinue
Remove-Item Env:SBS_SEED -ErrorAction SilentlyContinue
Remove-Item Env:SBS_DAYS -ErrorAction SilentlyContinue
Remove-Item Env:SBS_CUSTOMERS -ErrorAction SilentlyContinue
Remove-Item Env:SBS_ACCOUNTS -ErrorAction SilentlyContinue
Remove-Item Env:SBS_COMPANIES -ErrorAction SilentlyContinue
Remove-Item Env:SBS_DEVICES -ErrorAction SilentlyContinue
Remove-Item Env:SBS_IPS -ErrorAction SilentlyContinue
Remove-Item Env:SBS_BENEFICIARIES -ErrorAction SilentlyContinue
Remove-Item Env:SBS_TARGET_TRANSACTIONS -ErrorAction SilentlyContinue
Remove-Item Env:SBS_NEO4J_URI -ErrorAction SilentlyContinue
Remove-Item Env:SBS_NEO4J_USERNAME -ErrorAction SilentlyContinue
Remove-Item Env:SBS_NEO4J_PASSWORD -ErrorAction SilentlyContinue
Remove-Item Env:SBS_NEO4J_DATABASE -ErrorAction SilentlyContinue
Remove-Item Env:SBS_NEO4J_CLEAR_GRAPH -ErrorAction SilentlyContinue

if ($exitCode -ne 0) {
    Fail "Neo4j verification failed with exit code $exitCode."
}

Write-Host "SUCCESS: Neo4j export verification completed." -ForegroundColor Green
