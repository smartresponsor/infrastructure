#!/usr/bin/env python3
"""Native fixture: no configured database or external DSN."""
import os
from pathlib import Path
import subprocess

def query(sql):
    return subprocess.check_output(['/usr/lib/postgresql/16/bin/psql','-X','-A','-t','-v','ON_ERROR_STOP=1','-c',sql],text=True).strip()
assert query('SELECT current_database()')==os.environ['ENG28_TEST_DB_NAME']
assert query('SELECT (pg_control_system()).system_identifier')==os.environ['ENG28_TEST_DB_CLUSTER']
assert query('SELECT current_user')==os.environ['ENG28_TEST_DB_USER']
assert query('SELECT inet_server_addr() IS NULL')=='t'
assert query("SELECT current_setting('listen_addresses')")== ''
assert Path(os.environ['ENG28_TEST_SOCKET']).stat().st_mode&0o777==0o700
assert query("BEGIN; CREATE TABLE witness(id integer PRIMARY KEY); INSERT INTO witness VALUES (1); ROLLBACK; SELECT to_regclass('public.witness') IS NULL").splitlines()[-1]=='t'
assert query("SELECT count(*) FROM pg_tables WHERE schemaname='public'")=='0'
print('NATIVE_PRIVATE_CLUSTER_ROLLBACK_PASS 8')
