from typing import Dict, Any

# Validation service stub

def summary(sim_id: str) -> Dict[str, Any]:
    return {"status":"ok","data_quality": {"missing_values":0, "duplicates":0}}


def checklist(sim_id: str) -> Dict[str, Any]:
    return {"checks":[{"name":"schema_valid","ok":True},{"name":"drift_detection","ok":True}]}


def data_quality(sim_id: str) -> Dict[str, Any]:
    return {"rows":2300000, "columns": 32}
