from __future__ import annotations

import pandas as pd


def _safe_records(frame: pd.DataFrame, required_fields: list[str]) -> list[dict[str, object]]:
    rows = []
    for record in frame.to_dict(orient="records"):
        cleaned = {key: record.get(key) for key in required_fields if key in record and record.get(key) is not None}
        if cleaned:
            rows.append(cleaned)
    return rows


def export_to_neo4j(
    datasets: dict[str, pd.DataFrame],
    uri: str,
    username: str,
    password: str,
    database: str | None = None,
) -> None:
    try:
        from neo4j import GraphDatabase
    except ImportError as exc:
        raise ImportError(
            "Neo4j export requires the neo4j Python driver. Install with `pip install neo4j`."
        ) from exc

    driver = GraphDatabase.driver(uri, auth=(username, password))
    session = driver.session(database=database) if database else driver.session()
    try:
        session.execute_write(_commit_graph, datasets)
    finally:
        session.close()
        driver.close()


def _commit_graph(tx, datasets: dict[str, pd.DataFrame]) -> None:
    customers = _safe_records(datasets.get("customers", pd.DataFrame()), ["customer_id", "customer_type", "country", "city", "income_monthly", "risk_profile", "status"])
    accounts = _safe_records(datasets.get("accounts", pd.DataFrame()), ["account_id", "customer_id", "account_type", "currency", "country", "status", "initial_balance", "current_balance"])
    companies = _safe_records(datasets.get("companies", pd.DataFrame()), ["company_id", "company_name", "industry", "country", "city", "registration_date", "status", "company_type", "risk_profile"])
    devices = _safe_records(datasets.get("devices", pd.DataFrame()), ["device_id", "device_type", "OS", "browser", "device_model", "country", "first_seen", "last_seen", "is_emulator", "is_vpn_capable"])
    ips = _safe_records(datasets.get("ip_addresses", pd.DataFrame()), ["ip_id", "ip_address", "country", "city", "isp_type", "is_vpn", "is_proxy", "is_tor", "first_seen"])
    merchants = _safe_records(datasets.get("merchants", pd.DataFrame()), ["merchant_id", "merchant_name", "merchant_category", "country", "risk_profile"])
    beneficiaries = _safe_records(datasets.get("beneficiaries", pd.DataFrame()), ["beneficiary_id", "beneficiary_type", "account_id", "company_id", "country", "created_at", "risk_profile"])

    if customers:
        tx.run(
            "UNWIND $rows AS row MERGE (c:Customer {customer_id: row.customer_id}) SET c += row",
            rows=customers,
        )
    if accounts:
        tx.run(
            "UNWIND $rows AS row MERGE (a:Account {account_id: row.account_id}) SET a += row",
            rows=accounts,
        )
    if companies:
        tx.run(
            "UNWIND $rows AS row MERGE (co:Company {company_id: row.company_id}) SET co += row",
            rows=companies,
        )
    if devices:
        tx.run(
            "UNWIND $rows AS row MERGE (d:Device {device_id: row.device_id}) SET d += row",
            rows=devices,
        )
    if ips:
        tx.run(
            "UNWIND $rows AS row MERGE (i:IP {ip_id: row.ip_id}) SET i += row",
            rows=ips,
        )
    if merchants:
        tx.run(
            "UNWIND $rows AS row MERGE (m:Merchant {merchant_id: row.merchant_id}) SET m += row",
            rows=merchants,
        )
    if beneficiaries:
        tx.run(
            "UNWIND $rows AS row MERGE (b:Beneficiary {beneficiary_id: row.beneficiary_id}) SET b += row",
            rows=beneficiaries,
        )

    company_ownership = datasets.get("company_ownership", pd.DataFrame()).to_dict(orient="records")
    if company_ownership:
        rows = [row for row in company_ownership if row.get("company_id") and row.get("customer_id")]
        if rows:
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (c:Customer {customer_id: row.customer_id})
                MATCH (co:Company {company_id: row.company_id})
                MERGE (c)-[r:HAS_ROLE]->(co)
                SET r.role = row.role
                """,
                rows=rows,
            )

    account_devices = datasets.get("account_devices", pd.DataFrame()).to_dict(orient="records")
    if account_devices:
        rows = [row for row in account_devices if row.get("account_id") and row.get("device_id")]
        if rows:
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (a:Account {account_id: row.account_id})
                MATCH (d:Device {device_id: row.device_id})
                MERGE (a)-[:USES_DEVICE]->(d)
                """,
                rows=rows,
            )

    transactions = datasets.get("transactions", pd.DataFrame()).to_dict(orient="records")
    if transactions:
        rows = [row for row in transactions if row.get("sender_account_id") and row.get("receiver_account_id")]
        if rows:
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (a:Account {account_id: row.sender_account_id})
                MATCH (b:Account {account_id: row.receiver_account_id})
                MERGE (a)-[r:TRANSFERRED_TO]->(b)
                SET r.transaction_id = row.transaction_id, r.amount = row.amount, r.transaction_type = row.transaction_type
                """,
                rows=rows,
            )
        merchant_rows = [row for row in transactions if row.get("merchant_id") and row.get("sender_account_id")]
        if merchant_rows:
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (a:Account {account_id: row.sender_account_id})
                MATCH (m:Merchant {merchant_id: row.merchant_id})
                MERGE (a)-[:PAID_MERCHANT]->(m)
                """,
                rows=merchant_rows,
            )
        ip_rows = [row for row in transactions if row.get("ip_id") and row.get("sender_account_id")]
        if ip_rows:
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (a:Account {account_id: row.sender_account_id})
                MATCH (i:IP {ip_id: row.ip_id})
                MERGE (a)-[:USES_IP]->(i)
                """,
                rows=ip_rows,
            )

    account_beneficiaries = datasets.get("account_beneficiaries", pd.DataFrame()).to_dict(orient="records")
    if account_beneficiaries:
        rows = [row for row in account_beneficiaries if row.get("account_id") and row.get("beneficiary_id")]
        if rows:
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (a:Account {account_id: row.account_id})
                MATCH (b:Beneficiary {beneficiary_id: row.beneficiary_id})
                MERGE (a)-[:BENEFICIARY_OF]->(b)
                """,
                rows=rows,
            )
