"""Requirements list archive file and approval decisions."""
import sqlite3

from ..config import REQUIREMENTS_FILE
from .security_log import record_local_problem
from .submissions import (
    RequirementsApprovalError,
    appendix_format_problem,
    archive_byte_limits,
    atomic_text_file,
    requirements_format_problem,
    requirements_id_problem,
    requirements_identifier,
)
from ..storage import stored_values as _sv
from .. import errors as _errors
from .. import message_templates_zh as _mt


def latest_requirements(connection):
    row = connection.execute(
        _sv.SV_SQL_DDL_040
    ).fetchone()
    if row:
        document = {_mt.MT_MODEL_CONTEXT_PROTOCOL_049: row[0], _mt.MT_ARCHIVE_CONTEXT_SUMMARY_001: row[1], _mt.MT_ARCHIVE_CONTEXT_SUMMARY_002: REQUIREMENTS_FILE.name}
        identifier = requirements_identifier(row[1])
        if identifier:
            document[_mt.MT_ARCHIVE_CONTEXT_SUMMARY_005] = identifier
        return document
    # Allow the user to place a requirements file directly in the program folder rather than requiring DB import.
    if REQUIREMENTS_FILE.is_file():
        with REQUIREMENTS_FILE.open(encoding="utf-8", newline="") as archive:
            content = archive.read()
        document = {_mt.MT_MODEL_CONTEXT_PROTOCOL_049: _mt.MT_ARCHIVE_CONTEXT_SUMMARY_003, _mt.MT_ARCHIVE_CONTEXT_SUMMARY_001: content, _mt.MT_ARCHIVE_CONTEXT_SUMMARY_002: REQUIREMENTS_FILE.name}
        identifier = requirements_identifier(content)
        if identifier:
            document[_mt.MT_ARCHIVE_CONTEXT_SUMMARY_005] = identifier
        return document
    return {_sv.SV_MODEL_CONTEXT_PROTOCOL_003: _mt.MT_ARCHIVE_CONTEXT_SUMMARY_004}


def sync_requirements_file(connection):
    """Rebuild a missing requirements file, preserve any differing on-disk file, and return a conflict notice."""
    row = connection.execute(
        _sv.SV_SQL_DDL_014
    ).fetchone()
    if REQUIREMENTS_FILE.exists():
        if row is not None and REQUIREMENTS_FILE.read_bytes() != row[0].encode("utf-8"):
            detail = _sv.SV_ARCHIVE_CONFLICT_RECORD_001
            log_failed = False
            try:
                record_local_problem(connection, "requirements_archive_conflict", detail)
            except (sqlite3.Error, OSError):
                log_failed = True
            if log_failed:
                return _errors.make_message(
                    "archive_sync_conflict_log_failed",
                    _sv.SV_ARCHIVE_CONFLICT_RECORD_001 + _mt.MT_ARCHIVE_CONFLICT_UI_SUFFIX_001,
                )
            return _errors.make_message("archive_sync_conflict", _sv.SV_ARCHIVE_CONFLICT_RECORD_001)
        return None
    if row:
        atomic_text_file(REQUIREMENTS_FILE, row[0])


def decide_requirements(connection, number, status):
    row = connection.execute(
        _sv.SV_SQL_DDL_037, (number,)
    ).fetchone()
    if not row:
        return False
    # Do not record approved status if writing the file fails; reconcile from DB at startup outside the transaction.
    with connection:
        if status == _sv.SV_APPROVAL_STATUS_002:
            problem = requirements_id_problem(connection, row[0])
            if not problem and connection.execute(
                    _sv.SV_SQL_DDL_024, (number,)).fetchone():
                problem = requirements_format_problem(row[0], archive_byte_limits(connection)[0])
            if problem:
                raise _errors.make_error(RequirementsApprovalError, "archive_decide_requirements_l72", _mt.MT_TPL_ARCHIVE_003, problem=problem)
        changed = connection.execute(
            _sv.SV_SQL_DDL_047,
            (status, number)
        ).rowcount
        if changed and status == _sv.SV_APPROVAL_STATUS_002:
            atomic_text_file(REQUIREMENTS_FILE, row[0])
    return bool(changed)




def decide_appendix(connection, number, status):
    if status not in (_sv.SV_APPROVAL_STATUS_002, _sv.SV_APPROVAL_STATUS_001):
        raise ValueError("Unsupported appendix decision")
    with connection:
        if status == _sv.SV_APPROVAL_STATUS_002:
            row = connection.execute(
                _sv.SV_SQL_DDL_012, (number,)
            ).fetchone()
            if row:
                problem = appendix_format_problem(connection, row[0])
                if problem:
                    raise _errors.make_error(RequirementsApprovalError, "archive_decide_appendix_l95", _mt.MT_TPL_ARCHIVE_003, problem=problem)
        return bool(connection.execute(
            _sv.SV_SQL_DDL_001, (status, number)
        ).rowcount)


def pending_requirements(connection):
    return connection.execute(
        _sv.SV_SQL_DDL_045
    ).fetchall()


def list_appendices(connection):
    return connection.execute(
        "SELECT id, created_at, status, content FROM appendix_request ORDER BY id DESC"
    ).fetchall()


def appendix_review_row(connection, number):
    return connection.execute(_sv.SV_SQL_DDL_025, (number,)).fetchone()


def requirement_review_row(connection, number):
    return connection.execute(_sv.SV_SQL_DDL_010, (number,)).fetchone()
