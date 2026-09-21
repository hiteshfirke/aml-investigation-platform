#!/usr/bin/env python
"""Verify PostgreSQL export for AML simulator."""

from sqlalchemy import create_engine, text

def verify_postgres_export():
    """Verify data in PostgreSQL."""
    conn_string = 'postgresql://aml_user:aml_pass@localhost:5432/aml_sim'
    engine = create_engine(conn_string)
    
    print("PostgreSQL Tables and Row Counts:")
    print("=" * 60)
    
    with engine.connect() as conn:
        result = conn.execute(text("""
            SELECT table_name FROM information_schema.tables 
            WHERE table_schema = 'public' ORDER BY table_name
        """))
        
        tables = [row[0] for row in result]
        
        total_rows = 0
        for table in tables:
            result = conn.execute(text(f'SELECT COUNT(*) FROM "{table}"'))
            count = result.scalar()
            total_rows += count
            status = "[OK]" if count > 0 else "[EMPTY]"
            print(f"  {table:.<40} {count:>8,} {status}")
        
        print("=" * 60)
        print(f"  Total rows across all tables: {total_rows:,}")
        
        # Check for required AML tables
        required_tables = {
            'customers': 'Customers',
            'accounts': 'Accounts',
            'transactions': 'Transactions',
            'devices': 'Devices',
            'ip_addresses': 'IP Addresses',
            'beneficiaries': 'Beneficiaries',
            'criminal_scenarios': 'Criminal Scenarios',
            'login_events': 'Login Events',
        }
        
        print("\nRequired AML Tables Status:")
        print("=" * 60)
        all_present = True
        for table, desc in required_tables.items():
            result = conn.execute(text(f'SELECT COUNT(*) FROM "{table}"'))
            count = result.scalar()
            status = "[OK]" if count > 0 else "[MISSING]"
            print(f"  {desc:.<40} {count:>8,} {status}")
            if count == 0:
                all_present = False
        
        print("=" * 60)
        if all_present:
            print("SUCCESS: PostgreSQL export verification passed!")
            return True
        else:
            print("FAILED: Some required tables are empty or missing")
            return False

if __name__ == "__main__":
    success = verify_postgres_export()
    exit(0 if success else 1)
