#!/usr/bin/env python
"""Test PostgreSQL export for AML simulator."""

import pandas as pd
from sqlalchemy import create_engine, text

def test_connection():
    """Test basic connection to PostgreSQL."""
    conn_string = 'postgresql://aml_user:aml_pass@localhost:5432/aml_sim'
    engine = create_engine(conn_string)
    
    print("Testing PostgreSQL connection...")
    try:
        with engine.connect() as conn:
            result = conn.execute(text('SELECT 1'))
            print("[OK] Connection successful")
            
            # Check if tables exist
            result = conn.execute(text("""
                SELECT table_name FROM information_schema.tables 
                WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
            """))
            tables = [row[0] for row in result]
            print(f"[OK] Tables in database: {len(tables)}")
            if tables:
                print(f"     Tables: {', '.join(sorted(tables)[:10])}")
                
                # Get row counts
                for table in sorted(tables)[:5]:
                    result = conn.execute(text(f'SELECT COUNT(*) FROM "{table}"'))
                    count = result.scalar()
                    print(f"     {table}: {count} rows")
            return True
    except Exception as e:
        print(f"[ERROR] {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = test_connection()
    exit(0 if success else 1)
