"""Persistent turn delivery receipts."""
from collections import Counter
import json

from .submissions import requirements_identifier
from ..storage import stored_values as _sv
from .. import message_templates_zh as _mt


def output_failures(connection, reply_id):
    return connection.execute(
        "SELECT kind, reason FROM output_failure WHERE reply_id=? ORDER BY id", (reply_id,)
    ).fetchall()


def output_turn_counts(connection, reply_id):
    rows = connection.execute(_sv.SV_SQL_DDL_002, (reply_id,)).fetchall()
    failures = output_failures(connection, reply_id)
    pending = (_sv.SV_MEMORY_REQUEST_STORED_014, _sv.SV_NOTE_RECEIPT_PROTOCOL_002)
    approved = (_sv.SV_APPROVAL_STATUS_002, _sv.SV_MEMORY_REQUEST_STORED_011, _sv.SV_OUTPUT_DELIVERY_RECORD_007, _sv.SV_NOTE_RECEIPT_PROTOCOL_003)
    declined = (_sv.SV_APPROVAL_STATUS_001,)
    counts = {
        _sv.SV_OUTPUT_DELIVERY_RECORD_005: sum(row[2] in pending for row in rows),
        _sv.SV_OUTPUT_DELIVERY_RECORD_002: sum(row[2] in approved for row in rows),
        _sv.SV_OUTPUT_DELIVERY_RECORD_009: sum(row[2] in declined for row in rows),
        _sv.SV_MODEL_CONTEXT_PROTOCOL_005: rows,
        _sv.SV_MODEL_CONTEXT_PROTOCOL_004: failures,
    }
    links = connection.execute(_sv.SV_SQL_DDL_021, (reply_id,))
    for number, content in links:
        counts.setdefault(_sv.SV_OUTPUT_DELIVERY_RECORD_001, {})[number] = requirements_identifier(content)
    declaration = connection.execute(_sv.SV_SQL_DDL_043, (reply_id,)).fetchone()
    expected = json.loads(declaration[0]) if declaration and declaration[0] else None
    if expected is not None:
        recorded = Counter(kind for kind, _, decision in rows if decision in pending + approved + declined)
        recorded.update(kind for kind, reason in failures if reason.strip())
        if recorded != Counter(expected) or sum(recorded.values()) != len(rows) + len(failures):
            labels = lambda kinds: "、".join(f"{kind} {count}" for kind, count in kinds.items()) or _sv.SV_FLOW_EMPTY_PLACEHOLDER_001
            counts[_sv.SV_MODEL_CONTEXT_PROTOCOL_002] = (_sv.SV_TPL_OUTPUTS_016.format(p1=labels(Counter(expected)), p3=labels(recorded)))
    return counts


def previous_output_receipt(connection):
    reply_id = connection.execute(_sv.SV_SQL_DDL_032).fetchone()[0]
    if reply_id is None:
        return {}
    return {_mt.MT_PREVIOUS_OUTPUT_PROTOCOL_001: reply_id, **output_turn_counts(connection, reply_id)}


def output_item_label(kind, number, counts):
    identifier = counts.get(_sv.SV_OUTPUT_DELIVERY_RECORD_001, {}).get(number)
    return f"{kind} #{number}" + (_sv.SV_TPL_OUTPUTS_017.format(identifier=identifier) if kind == _sv.SV_OUTPUT_DELIVERY_RECORD_004 and identifier else "")


def delivery_reply_ids(connection, kind, number):
    return connection.execute(
        "SELECT DISTINCT reply_id FROM output_delivery WHERE kind=? AND target_id=?", (kind, number)
    ).fetchall()


def list_output_failures(connection):
    return connection.execute("""
            SELECT id, reply_id, kind FROM output_failure ORDER BY id DESC
        """).fetchall()


def output_failure_detail(connection, failure_id):
    return connection.execute(
        "SELECT reason, content FROM output_failure WHERE id=?", (failure_id,)
    ).fetchone()


def output_failure_content(connection, failure_id):
    return connection.execute(
        "SELECT content FROM output_failure WHERE id=?", (failure_id,)
    ).fetchone()


def recent_output_reply_ids(connection):
    return connection.execute(_sv.SV_SQL_DDL_023).fetchall()
