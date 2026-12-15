# Private PostgreSQL qualification (ENG28)

Infrastructure owns the disposable database lifecycle, not component migration
semantics. Run only trusted, reviewed qualification programs. The runner is
not a sandbox for arbitrary code and does not restrict other network access
by the child.

    python3 -I -B qualification/private-postgresql-qualification.py --parent /home/alex/smartresponse -- /usr/bin/python3 -I -B /absolute/path/to/qualification/private-postgresql-qualification-regression.py

Requires installed PostgreSQL 16 root-owned binaries, a nonroot caller and a
short writable physical parent path. Creates a new 0700 directory, initializes
a fresh cluster with peer-only local authentication, disables TCP listening,
uses a private Unix socket and verifies actual cluster system identifier,
database, user, transport and empty public schema. Does not inherit PG
variables or application credentials. Child gets explicit ENG28_TEST_SOCKET,
ENG28_TEST_DB_PORT, ENG28_TEST_DB_NAME, ENG28_TEST_DB_USER and
ENG28_TEST_DB_CLUSTER; verify them again in each DBAL test before writes.
Do not pass production config or bootstrap a production kernel.

Stops only its private cluster in finally, retains data/logs for investigation.
A forced process kill can prevent cleanup; inspect the printed private root,
never stop an unrelated cluster. Timeout or failed tests are not a pass.
A fixture pass does not establish live database schema, data compatibility,
migration admission, rollback readiness or runtime activation.
