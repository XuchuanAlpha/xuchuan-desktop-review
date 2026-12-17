"""Saving a conversation turn, turn repository queries and reply-chain verification."""
from dataclasses import dataclass, field
from datetime import datetime
import json
from typing import NamedTuple

from xuchuan import audit_trail
from xuchuan.domain import submission_guidance as guidance

from ..storage.db import unit_of_work
from ..text_safety import redact_data, redact_secrets, text_sha256
from .memory import stage_memory_request
from .outputs import output_item_label, output_turn_counts
from .submissions import (
    REQUIREMENTS_WARNING_PREFIX,
    submission_problem,
)
from ..storage import stored_values as _sv
from .. import errors as _errors
from .. import message_templates_zh as _mt


REPLY_BASELINE = "reply_baseline"
RESPONSE_BYTE_LIMIT = 16 * 1024 ** 2

DIAGNOSTIC_FIELDS = (
    ("local_tools", _sv.SV_TURN_STORED_RECORD_009),
    ("requirements", _sv.SV_DELIVERY_KIND_LABEL_001),
    ("archive_warning", _sv.SV_TURN_STORED_RECORD_026),
    ("appendix", _sv.SV_OUTPUT_DELIVERY_RECORD_004),
    ("output_failures", _sv.SV_TURN_STORED_RECORD_015),
    ("original_note", _sv.SV_TURN_STORED_RECORD_002),
    ("block_labels", _sv.SV_TURN_STORED_RECORD_025),
    ("integrity_mismatch", _sv.SV_TURN_STORED_RECORD_014),
    ("original_memory_blocks", _sv.SV_TURN_STORED_RECORD_006),
    ("reply_audit", _sv.SV_TURN_STORED_RECORD_016),
    ("note_source", _sv.SV_TURN_STORED_RECORD_004),
)


@dataclass(frozen=True)
class TurnResult:
    """Typed turn result passed from layer 3 (agent) to layer 4 (UI) and save_turn."""
    reply: str
    usage: dict = field(default_factory=dict)
    finish_reason: str | None = None
    note: str | None = None
    reasoning: str = ""
    proposal: list | dict | None = None
    program_status: str = ""
    blocked: int = 0
    local_tools: list | None = None
    requirements: str | None = None
    archive_warning: str | None = None
    appendix: str | None = None
    output_failures: list | None = None
    original_note: str | None = None
    block_labels: list | None = None
    integrity_mismatch: bool | None = None
    original_memory_blocks: list | None = None
    reply_audit: dict | None = None
    note_source: str | None = None

    def to_diagnostics(self):
        """Convert present diagnostic fields into the Chinese-key dict in canonical key order."""
        return {
            key: getattr(self, attr)
            for attr, key in DIAGNOSTIC_FIELDS
            if getattr(self, attr) is not None
        }


class ResponseTooLarge(ValueError):
    pass


def needs_reply_baseline(connection):
    return not connection.execute(
        "SELECT 1 FROM desktop_audit_event WHERE kind=? LIMIT 1", (REPLY_BASELINE,)).fetchone()


def conversation_rows(connection, upper):
    return connection.execute(
        "SELECT id,speaker,message FROM conversation WHERE id<=? ORDER BY id", (upper,)).fetchall()


def migrate_reply_baseline(connection):
    # Review fix (v35.5 r2): one append-only chain event records the conversation rows that existed
    # before reply verification. Old rows and old chain records are not rewritten.
    if not needs_reply_baseline(connection):
        return
    with connection:
        audit_trail.begin_immediate(connection)
        if not needs_reply_baseline(connection):
            return
        upper = connection.execute("SELECT coalesce(max(id),0) FROM conversation").fetchone()[0]
        rows = conversation_rows(connection, upper)
        audit_trail.append_locked(connection, REPLY_BASELINE, "", str(upper), {
            "count": len(rows), "max_id": upper, "sha256": guidance.baseline_digest(rows)})


def verify_replies(connection):
    """Review fix (v35.5 r2): compare conversation rows with the baseline and reply_recorded events.

    Returns (problems, covered, chained): the mismatch descriptions, the number of rows covered by
    the baseline, and the number of later rows matched with a chain event.
    """
    baseline = connection.execute(
        "SELECT metadata FROM desktop_audit_event WHERE kind=? ORDER BY id LIMIT 1", (REPLY_BASELINE,)).fetchone()
    if baseline is None:
        return [_errors.make_message("verify_replies_missing_baseline", _mt.MT_AUDIT_VERIFY_UI_MESSAGE_011)], 0, 0
    expected = guidance.parse_metadata(baseline[0])
    if expected is None or not isinstance(expected.get("max_id"), int):
        return [_errors.make_message("verify_replies_corrupt_baseline", _mt.MT_AUDIT_VERIFY_UI_MESSAGE_002)], 0, 0
    upper = expected["max_id"]
    problems = []
    old = conversation_rows(connection, upper)
    if len(old) != expected.get("count") or guidance.baseline_digest(old) != expected.get("sha256"):
        problems.append(_errors.make_message("verify_replies_baseline_mismatch", _mt.MT_AUDIT_VERIFY_UI_MESSAGE_007))
    claimed = {}
    for event_id, metadata in connection.execute(
            "SELECT id,metadata FROM desktop_audit_event WHERE kind='reply_recorded' ORDER BY id"):
        data = guidance.parse_metadata(metadata)
        if data is None:
            problems.append(_errors.make_message("verify_replies_corrupt_event", _mt.MT_TPL_TURNS_017, event_id=event_id))
            continue
        # Review fix (v35.5 r3): the event also fixes the speaker of each row.
        for key, checksum, speaker in (("question_id", "question_sha256", _mt.MT_AUDIT_VERIFY_UI_MESSAGE_010),
                                       ("reply_id", "stored_sha256", _sv.SV_FLOW_CONVERSATION_SPEAKER_001)):
            row_id = data.get(key)
            if not isinstance(row_id, int) or row_id <= upper:
                continue
            if row_id in claimed:
                problems.append(_errors.make_message("verify_replies_duplicate_row", _mt.MT_TPL_TURNS_018, row_id=row_id))
                continue
            claimed[row_id] = (data.get(checksum), speaker)
    chained = 0
    missing = object()
    for row_id, speaker, message in connection.execute(
            "SELECT id,speaker,message FROM conversation WHERE id>? ORDER BY id", (upper,)):
        expected = claimed.pop(row_id, missing)
        if expected is missing:
            problems.append(_errors.make_message("verify_replies_unlinked_row", _mt.MT_TPL_TURNS_019, row_id=row_id))
        elif expected[1] != speaker:
            problems.append(_errors.make_message("verify_replies_speaker_mismatch", _mt.MT_TPL_TURNS_020, row_id=row_id))
        elif expected[0] != text_sha256(message):
            problems.append(_errors.make_message("verify_replies_hash_mismatch", _mt.MT_TPL_TURNS_021, row_id=row_id))
        else:
            chained += 1
    for row_id in claimed:
        problems.append(_errors.make_message("verify_replies_missing_row", _mt.MT_TPL_TURNS_022, row_id=row_id))
    return problems, len(old), chained


class TurnSaved(NamedTuple):
    """R-07: what save_turn() wrote, so callers never guess row numbers afterwards."""
    question_id: int
    reply_id: int
    note_status: str
    delivery_reply_id: int | None = None
    appendix_request_id: int | None = None
    requirement_request_id: int | None = None
    archive_warning: str = ""


def verify_records_and_replies_snapshot(connection):
    """Compare guidance records and conversation rows inside one read snapshot."""
    with unit_of_work(connection):
        connection.execute("BEGIN")
        guidance_problems = guidance.verify_records(connection)
        problems, covered, chained = verify_replies(connection)
    return guidance_problems, problems, covered, chained


def save_task(connection, progress):
    connection.execute("""
            INSERT INTO task (id, progress) VALUES (1, ?)
            ON CONFLICT(id) DO UPDATE SET progress = excluded.progress
        """, (progress,))


def record_problem_event(connection, created_at, request_id):
    connection.execute(
        "INSERT INTO problem_event(created_at,request_id) VALUES (?,?)",
        (created_at, request_id),
    )


def reply_program_status_content(connection, reply_id):
    return connection.execute(
        "SELECT content FROM reply_program_status WHERE reply_id=?", (reply_id,)
    ).fetchone()


def reply_integrity_mismatch(connection, reply_id):
    return connection.execute(_sv.SV_SQL_DDL_005, (reply_id,)).fetchone()


def fetch_history_page(connection, before, limit):
    base = """
        SELECT c.id, c.speaker, c.message, r.content, p.content
        FROM conversation c LEFT JOIN reply_reasoning r ON r.reply_id = c.id
        LEFT JOIN reply_program_status p ON p.reply_id = c.id
    """
    if before is None:
        return connection.execute(base + " ORDER BY c.id DESC LIMIT ?", (limit,)).fetchall()[::-1]
    return connection.execute(base + " WHERE c.id < ? ORDER BY c.id DESC LIMIT ?",
                              (before, limit)).fetchall()[::-1]


def has_earlier_conversation(connection, first_id):
    return connection.execute("SELECT 1 FROM conversation WHERE id < ? LIMIT 1", (first_id,)).fetchone()


def save_turn(connection, question, result):
    if not isinstance(result, TurnResult):
        raise TypeError("save_turn expects a TurnResult")
    question, reply, reasoning, program_status = (
        redact_secrets(v) for v in (question, result.reply, result.reasoning, result.program_status)
    )
    note = redact_secrets(result.note) if result.note else None
    proposal = redact_data(result.proposal) if result.proposal else None
    outcome = result.to_diagnostics()
    structured = result.output_failures is not None
    failures = redact_data(list(outcome.pop(_sv.SV_TURN_STORED_RECORD_015, [])))
    appendix = redact_secrets(outcome.pop(_sv.SV_OUTPUT_DELIVERY_RECORD_004, ""))
    original_note = redact_secrets(outcome.pop(_sv.SV_TURN_STORED_RECORD_002, ""))
    original_memory_blocks = redact_data(list(outcome.pop(_sv.SV_TURN_STORED_RECORD_006, [])))
    reply_audit = outcome.pop(_sv.SV_TURN_STORED_RECORD_016, None)
    diagnostics = redact_data(outcome)
    diagnostics = {**diagnostics, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_010: datetime.now().astimezone().isoformat(timespec="seconds")}
    review_source = diagnostics.get(_sv.SV_TURN_STORED_RECORD_004) or _sv.SV_TURN_STORED_RECORD_022
    with unit_of_work(connection):
        audit_trail.begin_immediate(connection)
        source = connection.execute(
            _sv.SV_SQL_DDL_008,
            (question,),
        ).lastrowid
        reply_id = connection.execute(
            _sv.SV_SQL_DDL_018,
            (reply,),
        ).lastrowid
        # A102: link the request that gave the final text to the reply row, in this transaction.
        # Review fix (v35.5 r2): every saved turn is chained, also without an outbound audit, and the
        # question text hash is recorded, so local-record verification can compare both conversation rows.
        audit = reply_audit or {}
        audit_trail.append_locked(connection, "reply_recorded", audit.get("turn_id") or "",
                                  audit.get("request_id") or "", {
            "reply_id": reply_id, "question_id": source,
            "question_sha256": text_sha256(question),
            "response_sha256": audit.get("response_sha256"),
            "parsed_sha256": audit.get("parsed_sha256"),
            "stored_sha256": text_sha256(reply),
            "lone_surrogates_replaced": audit.get("lone_surrogates_replaced", 0),
        })
        if program_status or result.blocked or diagnostics:
            connection.execute(
                """INSERT INTO reply_program_status (reply_id, content, blocked, created_at, diagnostics)
                   VALUES (?, ?, ?, ?, ?)""",
                (reply_id, program_status, result.blocked, datetime.now().isoformat(sep=" ", timespec="seconds"),
                 json.dumps(diagnostics or {}, ensure_ascii=False)),
            )
        if reasoning:
            connection.execute(
                "INSERT INTO reply_reasoning (reply_id, content) VALUES (?, ?)",
                (reply_id, reasoning),
            )
        deliveries = []
        note_id = None
        status = _sv.SV_TURN_STORED_RECORD_023
        if note:
            existing = connection.execute(_sv.SV_SQL_DDL_007, (note,)).fetchone()
            if existing:
                note_id, pending, revoked, rejected = existing
                status = _sv.SV_NOTE_RECEIPT_PROTOCOL_001 if pending else _sv.SV_APPROVAL_STATUS_001 if rejected else _sv.SV_NOTE_RECEIPT_PROTOCOL_003 if revoked else _sv.SV_TURN_STORED_RECORD_028
                if original_note:
                    failures.append((_sv.SV_DELIVERY_KIND_LABEL_003, status, original_note))
            else:
                note_id = connection.execute(
                    "INSERT INTO agent_note (source_id, content, review_source, review_pending, revoked) VALUES (?, ?, ?, ?, ?)",
                    (source, note, review_source, 1, 1),
                ).lastrowid
                status = _sv.SV_NOTE_RECEIPT_PROTOCOL_002
                deliveries.append((_sv.SV_DELIVERY_KIND_LABEL_003, note_id))
        elif structured:
            reasons = [reason for kind, reason, _ in failures if kind == _sv.SV_DELIVERY_KIND_LABEL_003]
            if reasons:
                status = _sv.SV_TURN_STORED_RECORD_011 + "；".join(reasons)
        connection.execute(
            "INSERT INTO note_receipt (reply_id, note_id, status) VALUES (?, ?, ?)",
            (reply_id, note_id, status),
        )
        requirements = diagnostics.get(_sv.SV_DELIVERY_KIND_LABEL_001)
        if requirements:
            diagnostics.pop(_sv.SV_DELIVERY_KIND_LABEL_001)
            problem = submission_problem(connection, _sv.SV_DELIVERY_KIND_LABEL_001, requirements, check_format=structured)
            if problem:
                if structured:
                    failures.append((_sv.SV_DELIVERY_KIND_LABEL_001, problem, requirements))
                warning = problem + _sv.SV_TURN_STORED_RECORD_024
                diagnostics[_sv.SV_TURN_STORED_RECORD_026] = warning
                program_status += "\n" + REQUIREMENTS_WARNING_PREFIX + warning
            else:
                diagnostics[_sv.SV_TURN_STORED_RECORD_001] = connection.execute(
                    _sv.SV_SQL_DDL_006,
                    (requirements, diagnostics[_sv.SV_FILE_SECURITY_EVENT_SCHEMA_010]),
                ).lastrowid
                deliveries.append((_sv.SV_DELIVERY_KIND_LABEL_001, diagnostics[_sv.SV_TURN_STORED_RECORD_001]))
        if appendix:
            problem = submission_problem(connection, _sv.SV_OUTPUT_DELIVERY_RECORD_004, appendix)
            if problem:
                failures.append((_sv.SV_OUTPUT_DELIVERY_RECORD_004, problem, appendix))
                appendix = ""
        if appendix:
            number = connection.execute(
                _sv.SV_SQL_DDL_033,
                (reply_id, appendix, diagnostics[_sv.SV_FILE_SECURITY_EVENT_SCHEMA_010]),
            ).lastrowid
            diagnostics[_sv.SV_TURN_STORED_RECORD_005] = number
            deliveries.append((_sv.SV_OUTPUT_DELIVERY_RECORD_004, number))
        if proposal:
            for index, request in enumerate(proposal if isinstance(proposal, list) else [proposal]):
                number = stage_memory_request(connection, request)
                decision, detail = connection.execute("SELECT status, detail FROM memory_request WHERE id=?", (number,)).fetchone()
                if decision == _sv.SV_MEMORY_REQUEST_STORED_014:
                    deliveries.append((_sv.SV_DELIVERY_KIND_LABEL_002, number))
                else:
                    original = (original_memory_blocks[index] if index < len(original_memory_blocks)
                                else json.dumps(request, ensure_ascii=False))
                    failures.append((_sv.SV_DELIVERY_KIND_LABEL_002, detail, original))
        connection.executemany(
            "INSERT INTO output_delivery (reply_id, kind, target_id) VALUES (?, ?, ?)",
            ((reply_id, kind, target) for kind, target in deliveries),
        )
        connection.executemany(
            "INSERT INTO output_failure (reply_id, kind, reason, content) VALUES (?, ?, ?, ?)",
            ((reply_id, kind, reason, content) for kind, reason, content in failures),
        )
        lines = [program_status] if program_status else []
        connection.execute("UPDATE reply_program_status SET diagnostics=? WHERE reply_id=?",
                           (json.dumps(diagnostics, ensure_ascii=False), reply_id))
        counts = output_turn_counts(connection, reply_id)
        anomaly = counts.get(_sv.SV_MODEL_CONTEXT_PROTOCOL_002)
        if deliveries or failures or anomaly:
            lines.append(_sv.SV_TPL_TURNS_031.format(reply_id=reply_id, p3=counts[_sv.SV_OUTPUT_DELIVERY_RECORD_005], p5=counts[_sv.SV_OUTPUT_DELIVERY_RECORD_002], p7=counts[_sv.SV_OUTPUT_DELIVERY_RECORD_009], p9=len(failures)))
        for kind, number, decision in counts[_sv.SV_MODEL_CONTEXT_PROTOCOL_005]:
            lines.append(f"  {output_item_label(kind, number, counts)} · {decision}")
        for kind, reason, _ in failures:
            lines.append(_sv.SV_TPL_TURNS_032.format(kind=kind, reason=reason))
        if anomaly:
            lines.append(_sv.SV_TURN_STORED_RECORD_027 + anomaly)
        connection.execute("UPDATE reply_program_status SET content=? WHERE reply_id=?",
                           ("\n".join(lines), reply_id))
    delivery_reply_id = reply_id if (deliveries or failures or anomaly) else None
    appendix_request_id = diagnostics.get(_sv.SV_TURN_STORED_RECORD_005)
    requirement_request_id = diagnostics.get(_sv.SV_TURN_STORED_RECORD_001)
    archive_warning = diagnostics.get(_sv.SV_TURN_STORED_RECORD_026) or ""
    return TurnSaved(
        source,
        reply_id,
        status,
        delivery_reply_id=delivery_reply_id,
        appendix_request_id=appendix_request_id,
        requirement_request_id=requirement_request_id,
        archive_warning=archive_warning,
    )
