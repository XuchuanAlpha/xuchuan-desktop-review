"""Startup schema migration and the pre-migration backups."""
from uuid import uuid4

from xuchuan import audit_trail
from xuchuan.domain import submission_guidance as guidance

from . import config
from .domain.security_log import delivery_marker, mark_delivered
from .domain.turns import migrate_reply_baseline, needs_reply_baseline
from .storage.backup import backup_database
from .storage.db import SCHEMA_VERSION, schema_version
from .storage import stored_values as _sv

_SET_SCHEMA_VERSION = f"PRAGMA user_version = {SCHEMA_VERSION}"


def backup_before_output_migration(connection, directory):
    if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='output_delivery'").fetchone():
        return
    directory.mkdir(parents=True, exist_ok=True)
    backup_database(connection, directory / f"pre-v35.2-{uuid4().hex}.sqlite")


def backup_before_v35_5(connection, directory):
    """A102/A104: back up before the v35.5 boundary, baseline and candidate tables are added."""
    has_chain = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='desktop_audit_event'").fetchone()
    if not guidance.needs_migration(connection) and has_chain and not needs_reply_baseline(connection):
        return None
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"pre-v35.5-{uuid4().hex}.sqlite"
    backup_database(connection, target)
    return target


def backup_before_round2(connection, directory):
    has_metadata = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='delivery_marker'"
    ).fetchone()
    if has_metadata and delivery_marker(connection, "migration:v35.3", ""):
        return False
    directory.mkdir(parents=True, exist_ok=True)
    backup_database(connection, directory / f"pre-v35.3-{uuid4().hex}.sqlite")
    return True


def initialize(connection):
    audit_trail.initialize(connection)
    guidance.initialize(connection)
    connection.executescript(_sv.SV_SQL_DDL_011)

    note_columns = {field[1] for field in connection.execute("PRAGMA table_info(agent_note)")}
    if "review_source" not in note_columns:
        connection.execute("ALTER TABLE agent_note ADD COLUMN review_source TEXT NOT NULL DEFAULT ''")

    if "review_pending" not in note_columns:
        connection.execute("ALTER TABLE agent_note ADD COLUMN review_pending INTEGER NOT NULL DEFAULT 0")

    event_columns = {row[1] for row in connection.execute("PRAGMA table_info(file_security_event)")}
    if "file_key" not in event_columns:
        connection.execute("ALTER TABLE file_security_event ADD COLUMN file_key TEXT NOT NULL DEFAULT ''")
    if "details" not in event_columns:
        connection.execute("ALTER TABLE file_security_event ADD COLUMN details TEXT NOT NULL DEFAULT '{}'")

    program_columns = {field[1] for field in connection.execute("PRAGMA table_info(reply_program_status)")}
    if "diagnostics" not in program_columns:
        connection.execute("ALTER TABLE reply_program_status ADD COLUMN diagnostics TEXT NOT NULL DEFAULT '{}'")
    columns = {field[1] for field in connection.execute("PRAGMA table_info(memory_request)")}
    if "archived" not in columns:
        connection.execute("ALTER TABLE memory_request ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")
    # Explicit, non-interpolated migration statements keep the schema reviewable.
    migrations = {
        "target": "ALTER TABLE memory_request ADD COLUMN target TEXT NOT NULL DEFAULT ''",
        "planned_memory": "ALTER TABLE memory_request ADD COLUMN planned_memory TEXT NOT NULL DEFAULT ''",
        "created_at": "ALTER TABLE memory_request ADD COLUMN created_at TEXT NOT NULL DEFAULT ''",
        "operation": "ALTER TABLE memory_request ADD COLUMN operation TEXT NOT NULL DEFAULT ''",
        "category": "ALTER TABLE memory_request ADD COLUMN category TEXT NOT NULL DEFAULT ''",
        "requested_index": "ALTER TABLE memory_request ADD COLUMN requested_index TEXT NOT NULL DEFAULT ''",
    }
    for field, statement in migrations.items():
        if field not in columns:
            connection.execute(statement)
    connection.commit()
    migrate_reply_baseline(connection)


# The migration judgement of run_desktop (v36.3 r2 lines 5568-5587), moved as one function:
# the same statements in the same order, with the same arguments and backup name prefixes.
def upgrade_database(connection, existing):
    needs_version = schema_version(connection) == 0
    if existing and needs_version:
        directory = config.BACKUP_DIRECTORY
        directory.mkdir(parents=True, exist_ok=True)
        backup_database(connection, directory / f"pre-v36.10-{uuid4().hex}.sqlite")
    backed_up = existing and backup_before_round2(connection, config.BACKUP_DIRECTORY)
    if existing and not connection.execute(
            "SELECT 1 FROM sqlite_master WHERE name='submission_guidance_decision'"
    ).fetchone():
        config.BACKUP_DIRECTORY.mkdir(parents=True, exist_ok=True)
        backup_database(connection, config.BACKUP_DIRECTORY / f"pre-v35.4.1a-{uuid4().hex}.sqlite")
    if existing and audit_trail.needs_migration(connection):
        config.BACKUP_DIRECTORY.mkdir(parents=True, exist_ok=True)
        backup_database(connection, config.BACKUP_DIRECTORY / f"pre-v35.4.1b-{uuid4().hex}.sqlite")
    if existing and not connection.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' "
        "AND name IN ('submission_guidance_judgment', 'local_program_problem')"
    ).fetchone()[0] == 2:
        config.BACKUP_DIRECTORY.mkdir(parents=True, exist_ok=True)
        backup_database(connection, config.BACKUP_DIRECTORY / f"pre-v35.4.2-{uuid4().hex}.sqlite")
    if existing:
        backup_before_v35_5(connection, config.BACKUP_DIRECTORY)
    initialize(connection)
    if backed_up or not existing:
        mark_delivered(connection, "migration:v35.3", "completed")
    if needs_version:
        with connection:
            connection.execute(_SET_SCHEMA_VERSION)
