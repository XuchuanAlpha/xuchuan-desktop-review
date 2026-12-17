"""Local problem records, file security log and delivery markers."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re

from xuchuan import audit_trail

from ..config import VERSION
from ..text_safety import redact_data, redact_secrets
from ..storage import stored_values as _sv
from .. import message_templates_zh as _mt


def record_local_problem(connection, category, detail):
    # Callers pass program-owned text and locally generated identifiers only.
    with connection:
        connection.execute(
            "INSERT INTO local_program_problem(created_at, category, detail) VALUES (?, ?, ?)",
            (audit_trail.timestamp(), category, detail),
        )


def problem_report(connection, steps="", key=""):
    # Whitelist metadata only. Never include file names, outcomes or file contents.
    rows = connection.execute("""SELECT id, created_at, file_key, details
        FROM file_security_event ORDER BY id DESC LIMIT 7""").fetchall()
    incidents = connection.execute("SELECT id, created_at, request_id FROM problem_event ORDER BY id DESC LIMIT 1").fetchall()
    lines = [f"incident#{number} {created} request={request_id} file=none"
             for number, created, request_id in incidents]
    for number, created, file_key, details in reversed(rows[-6:] if incidents else rows):
        try:
            meta = json.loads(details or "{}")
        except (ValueError, TypeError):
            meta = {}
        # Correlation values are hashed: model-controlled ids may contain secrets or paths.
        request = str(meta.get(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_007) or "unknown")
        request_code = hashlib.sha256(request.encode("utf-8")).hexdigest()[:12]
        safe_time = str(created) if re.fullmatch(r"[0-9T :+.Z-]{10,35}", str(created)) else "unknown"
        code = str(file_key)[:8] if re.fullmatch(r"[a-f0-9]{64}", str(file_key)) else "unknown"
        lines.append(f"#{number} {safe_time} request_hash={request_code} file={code}")
    if not lines:
        lines.append("No file events recorded; request=none file=none")
    excerpt = "\n".join(lines)
    safe_steps = redact_secrets(steps, key)
    safe_steps = re.sub(r"(?:[A-Za-z]:[\\/]|/)(?:[^\s\"<>]+)", "[PATH]", safe_steps)
    # No automatic chat/error text in the report. The user supplies reproduction steps.
    return (f"Xuchuan v{VERSION} problem report\nReproduction steps (review before sharing):\n"
            f"{safe_steps[:2000]}\n\nLocal metadata excerpt (latest events; may precede failure):\n{excerpt}")


def local_clock(connection, now=None):
    now = (now or datetime.now().astimezone()).astimezone()
    clock = {_sv.SV_FILE_SECURITY_EVENT_SCHEMA_023: now.isoformat(timespec="seconds"), _sv.SV_FILE_SECURITY_EVENT_SCHEMA_025: now.tzname()}
    row = connection.execute(_sv.SV_SQL_DDL_027).fetchone()
    if row and row[0]:
        try:
            previous = datetime.fromisoformat(json.loads(row[1] or "{}").get(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_010) or row[0]).astimezone()
            elapsed = int((now.astimezone(timezone.utc) - previous.astimezone(timezone.utc)).total_seconds())
        except (TypeError, ValueError, AttributeError, OverflowError):
            return clock
        clock[_sv.SV_FILE_SECURITY_EVENT_SCHEMA_018] = previous.isoformat(timespec="seconds")
        if elapsed >= 0:
            clock[_sv.SV_FILE_SECURITY_EVENT_SCHEMA_028] = elapsed
    return clock


def describe_file_identity(identity):
    if identity is None:
        return None
    return dict(zip((_sv.SV_FILE_SECURITY_EVENT_SCHEMA_032, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_015, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_022, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_016, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_011), identity))


def file_path_key(path):
    return hashlib.sha256(os.path.normcase(str(path)).encode("utf-8")).hexdigest()


def record_file_security(connection, event, round_id):
    previous = None
    event = redact_data(event)
    with connection:
        if event[_sv.SV_FILE_SECURITY_EVENT_SCHEMA_012] == _sv.SV_FILE_SECURITY_EVENT_SCHEMA_029:
            row = connection.execute(_sv.SV_SQL_DDL_031, (event[_sv.SV_FILE_SECURITY_EVENT_SCHEMA_001],)).fetchone()
            if row:
                saved = json.loads(row[1])
                previous = {_sv.SV_FILE_SECURITY_EVENT_SCHEMA_026: row[0], _sv.SV_MODEL_CONTEXT_PROTOCOL_001: saved.get(_sv.SV_MODEL_CONTEXT_PROTOCOL_001, _sv.SV_SECURITY_LOG_MODEL_LINE_001),
                            _sv.SV_FILE_SECURITY_EVENT_SCHEMA_014: saved.get(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_005)}
        details = {name: event.get(name) for name in (_sv.SV_FILE_SECURITY_EVENT_SCHEMA_031, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_005, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_033,
                                                       _sv.SV_FILE_SECURITY_EVENT_SCHEMA_007, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_036, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_024, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_009, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_027,
                                                       _sv.SV_FILE_SECURITY_EVENT_SCHEMA_034, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_017, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_020)}
        if event.get(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_013):
            details[_sv.SV_FILE_SECURITY_EVENT_SCHEMA_013] = event[_sv.SV_FILE_SECURITY_EVENT_SCHEMA_013]
        details[_sv.SV_MODEL_CONTEXT_PROTOCOL_001] = round_id
        if event[_sv.SV_FILE_SECURITY_EVENT_SCHEMA_012] == _sv.SV_FILE_SECURITY_EVENT_SCHEMA_029:
            details[_sv.SV_FILE_SECURITY_EVENT_SCHEMA_006] = previous
        connection.execute("""
            INSERT INTO file_security_event (created_at, path, phase, outcome, file_key, details)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (event.get(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_017) or datetime.now().astimezone().isoformat(timespec="seconds"), event[_sv.SV_FLOW_FILE_SECURITY_EVENT_001],
              event[_sv.SV_FILE_SECURITY_EVENT_SCHEMA_012], event[_sv.SV_MODEL_CONTEXT_PROTOCOL_006], event[_sv.SV_FILE_SECURITY_EVENT_SCHEMA_001], json.dumps(details, ensure_ascii=False)))
    return previous


FILE_SECURITY_PHASES = frozenset((_sv.SV_FILE_SECURITY_EVENT_SCHEMA_029, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_019, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_002, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_008, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_003, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_004))


def security_snapshot_fingerprint(snapshot):
    if not isinstance(snapshot, dict):
        return _sv.SV_FLOW_EMPTY_PLACEHOLDER_001
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:8]


def model_security_log(connection, on_demand=False):
    """Return up to 8 lines / 4 KiB per batch, prioritizing anomalies while preserving time, file, request, offset, and decision keys."""
    cursor = int(delivery_marker(connection, "file_events", 0))
    upper = connection.execute(
        "SELECT max(id) FROM file_security_event WHERE id > ?", (cursor,)
    ).fetchone()[0]
    rows = connection.execute(_sv.SV_SQL_DDL_041, (cursor,)).fetchall()
    total = len(rows)
    lines, seen_decisions = [], set()
    max_events = 7 if total > 8 else 8  # Reserve the eighth line for the "remaining M entries" summary.
    for number, created, path, phase, outcome, file_key, details in rows:
        if phase not in FILE_SECURITY_PHASES:
            continue  # Legacy phases are no longer injected into model context; full local records remain in SQLite.
        try:
            meta = json.loads(details or '{}')
        except (TypeError, ValueError):
            meta = {}
        decision = str(meta.get(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_031) or "-")
        first = decision not in seen_decisions
        snapshot = meta.get(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_005) or meta.get(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_033)
        fingerprint = security_snapshot_fingerprint(snapshot)
        same = fingerprint if first or decision == '-' else _mt.MT_SECURITY_LOG_MODEL_LINE_002
        basename = Path(path).name if path else ''
        if not basename:
            basename = _mt.MT_SECURITY_LOG_MODEL_LINE_012 + str(file_key or _mt.MT_SECURITY_LOG_MODEL_LINE_003)[:8]
        if len(basename) > 100:
            basename = basename[:84] + '…' + str(file_key or '')[:8]
        when = str(created or _mt.MT_SECURITY_LOG_MODEL_LINE_004).replace('T', ' ')
        when = when[:19] if len(when) >= 19 else when
        req_id = str(meta.get(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_007) or _sv.SV_SECURITY_LOG_MODEL_LINE_001)[:96]
        offset = meta.get(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_036)
        offset_label = str(offset) if type(offset) is int else '?'
        round_id = str(meta.get(_sv.SV_MODEL_CONTEXT_PROTOCOL_001) or _sv.SV_SECURITY_LOG_MODEL_LINE_001)
        result = str(outcome or '').replace('\n', ' ')[:330]
        if meta.get(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_013):
            result += " · " + str(meta[_sv.SV_FILE_SECURITY_EVENT_SCHEMA_013])[:32]
        line = (_mt.MT_TPL_SECURITY_LOG_011.format(number=number, when=when, phase=phase, basename=basename, req_id=req_id, offset_label=offset_label, decision=decision, round_id=round_id, same=same, result=result))
        if len(lines) >= max_events:
            break
        remaining = total - (len(lines) + 1)
        candidate = lines + [line]
        if remaining:
            candidate += [_mt.MT_TPL_SECURITY_LOG_012.format(remaining=remaining)]
        if len(json.dumps(candidate, ensure_ascii=False).encode('utf-8')) > 4096:
            break
        lines.append(line)
        seen_decisions.add(decision)
    if total > len(lines):
        summary = _mt.MT_TPL_SECURITY_LOG_013.format(p1=total - len(lines))
        while lines and len(json.dumps(lines + [summary], ensure_ascii=False).encode('utf-8')) > 4096:
            lines.pop()
            summary = _mt.MT_TPL_SECURITY_LOG_013.format(p1=total - len(lines))
        lines.append(summary)
    return lines, upper or cursor


def delivery_marker(connection, name, default):
    row = connection.execute("SELECT value FROM delivery_marker WHERE name=?", (name,)).fetchone()
    return row[0] if row else default


def mark_delivered(connection, name, value):
    with connection:
        connection.execute("INSERT INTO delivery_marker VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                           (name, value))


def audit_trail_page(connection, before_id, boundary, archived):
    return connection.execute("""
                SELECT e.id,e.time,e.kind,e.turn_id,e.reference,e.metadata,r.metadata
                FROM desktop_audit_event e
                LEFT JOIN desktop_audit_event r
                    ON e.kind='outbound_pending' AND r.reference=e.reference AND r.kind='outbound_result'
                WHERE (e.id < ? OR ? IS NULL) AND (e.time < ?) = ?
                ORDER BY e.id DESC LIMIT 101
            """, (before_id, before_id, boundary, archived)).fetchall()


def recent_local_problems(connection):
    return connection.execute(
        "SELECT created_at,detail FROM local_program_problem ORDER BY id DESC LIMIT 100"
    ).fetchall()


def recent_reference_file_events(connection):
    return connection.execute(_sv.SV_SQL_DDL_004).fetchall()


def recent_guidance_events(connection):
    return connection.execute(
        "SELECT time,round_id,kind,detail FROM submission_guidance_event ORDER BY id DESC LIMIT 40"
    ).fetchall()


def recent_guidance_decisions(connection):
    return connection.execute("""
            SELECT d.id,d.name,d.sha256,d.decision,d.proposer,d.approver,d.summary,d.created_at,
                   j.opinion,j.answer,j.expression,j.memory,j.identity,j.extra_confirmed
            FROM submission_guidance_decision d
            LEFT JOIN submission_guidance_judgment j ON j.decision_id=d.id
            ORDER BY d.id DESC LIMIT 30
        """).fetchall()


def recent_guidance_candidates(connection):
    return connection.execute("""
            SELECT time,name,approved_sha256,candidate_sha256,operation,count
            FROM submission_guidance_candidate ORDER BY id DESC LIMIT 30
        """).fetchall()


def recent_archive_warning_statuses(connection, warning_prefix):
    return connection.execute("""
            SELECT reply_id, created_at, content FROM reply_program_status
            WHERE instr(content, ?) > 0 ORDER BY reply_id DESC LIMIT 100
        """, (warning_prefix,)).fetchall()


def recent_search_events(connection):
    return connection.execute("""
            SELECT created_at, query, source, confirmed, outcome, detail FROM search_event ORDER BY id DESC
        """).fetchall()


def file_security_decision_rows(connection):
    return connection.execute(_sv.SV_SQL_DDL_003).fetchall()


def recent_history_notice_statuses(connection):
    return connection.execute(_sv.SV_SQL_DDL_016).fetchall()


def recent_legacy_tool_statuses(connection):
    return connection.execute(_sv.SV_SQL_DDL_038).fetchall()
