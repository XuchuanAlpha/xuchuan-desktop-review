"""Database file checks: damage classification, validation and transaction boundary."""
from contextlib import contextmanager
import sqlite3
from .. import errors as _errors
from .. import message_templates_zh as _mt


SCHEMA_VERSION = 1

CURRENT_SCHEMA_TABLES = {
    "agent_note": frozenset({"id", "source_id", "content", "created_at", "revoked", "review_source", "review_pending"}),
    "appendix_request": frozenset({"id", "reply_id", "status", "content", "created_at"}),
    "backup_retention": frozenset({"id", "hours", "days"}),
    "chat_appearance": frozenset({"id", "family", "size"}),
    "conversation": frozenset({"id", "speaker", "message"}),
    "daily_usage": frozenset({"day", "tokens"}),
    "delivery_marker": frozenset({"name", "value"}),
    "desktop_audit_event": frozenset({"id", "time", "kind", "turn_id", "reference", "metadata", "previous", "digest"}),
    "desktop_audit_head": frozenset({"singleton", "record_count", "digest"}),
    "file_security_event": frozenset({"id", "created_at", "path", "phase", "outcome", "file_key", "details"}),
    "local_program_problem": frozenset({"id", "created_at", "category", "detail"}),
    "long_term_memory": frozenset({"id", "content"}),
    "memory_request": frozenset({
        "id", "original", "replacement", "reason", "base_memory", "status", "detail",
        "archived", "target", "planned_memory", "created_at", "operation", "category", "requested_index",
    }),
    "note_receipt": frozenset({"reply_id", "note_id", "status"}),
    "output_delivery": frozenset({"id", "reply_id", "kind", "target_id"}),
    "output_failure": frozenset({"id", "reply_id", "kind", "reason", "content"}),
    "problem_event": frozenset({"id", "created_at", "request_id"}),
    "reply_program_status": frozenset({"reply_id", "content", "blocked", "created_at", "diagnostics"}),
    "reply_reasoning": frozenset({"reply_id", "content"}),
    "requirement_request": frozenset({"id", "content", "status", "created_at"}),
    "search_event": frozenset({"id", "created_at", "query", "source", "confirmed", "outcome", "detail"}),
    "submission_guidance_candidate": frozenset({
        "id", "time", "name", "approved_sha256", "candidate_sha256", "operation", "count",
    }),
    "submission_guidance_decision": frozenset({
        "id", "name", "sha256", "content", "decision", "proposer", "approver", "summary", "created_at",
    }),
    "submission_guidance_event": frozenset({"id", "round_id", "time", "kind", "detail"}),
    "submission_guidance_judgment": frozenset({
        "decision_id", "opinion", "answer", "expression", "memory", "identity", "extra_confirmed",
    }),
    "submission_guidance_marker": frozenset({"id", "time", "name", "value"}),
    "task": frozenset({"id", "progress"}),
}

LEGACY_OPTIONAL_COLUMNS = {
    "agent_note": frozenset({"review_source", "review_pending"}),
    "file_security_event": frozenset({"file_key", "details"}),
    "reply_program_status": frozenset({"diagnostics"}),
    "memory_request": frozenset({
        "archived", "target", "planned_memory", "created_at", "operation", "category", "requested_index",
    }),
}


class DatabaseDamaged(sqlite3.DatabaseError):
    pass


def schema_version(connection):
    return connection.execute("PRAGMA user_version").fetchone()[0]


def has_user_tables(connection):
    return connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' LIMIT 1"
    ).fetchone() is not None


def validate_xuchuan_schema(connection, *, error_cls=DatabaseDamaged):
    """Positive schema check for supported v1 and legacy v0 Xuchuan layouts."""
    version = schema_version(connection)
    user_tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }
    valid = (
        version in (0, SCHEMA_VERSION)
        and bool(user_tables)
        and user_tables.issubset(CURRENT_SCHEMA_TABLES)
    )
    required_map = {}
    if valid and version == SCHEMA_VERSION:
        valid = user_tables == set(CURRENT_SCHEMA_TABLES)
        required_map = CURRENT_SCHEMA_TABLES
    elif valid:
        valid = {"conversation", "task"}.issubset(user_tables)
        required_map = {
            name: CURRENT_SCHEMA_TABLES[name] - LEGACY_OPTIONAL_COLUMNS.get(name, frozenset())
            for name in user_tables
        }
    if valid:
        for table, required_cols in required_map.items():
            actual_cols = {row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')}
            if not required_cols.issubset(actual_cols):
                valid = False
                break
    if not valid:
        raise _errors.make_error(error_cls, "db_validate_schema_invalid", _mt.MT_DB_STARTUP_ERROR_002)


def validate_database(connection):
    if connection.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise _errors.make_error(DatabaseDamaged, "db_validate_database_l12", _mt.MT_DB_STARTUP_ERROR_001)


def damaged(error):
    code = getattr(error, "sqlite_errorcode", 0)
    return isinstance(error, DatabaseDamaged) or (
        code & 255
    ) in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


@contextmanager
def unit_of_work(connection):
    """Run one transaction with the exact semantics of `with connection:`."""
    with connection:
        yield connection
