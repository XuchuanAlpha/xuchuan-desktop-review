"""Long-term memory: plans, snapshots, requests and decisions."""
from datetime import datetime
import hashlib
import re

from ..config import DEFAULT_MEMORY, MEMORY_LIMIT
from .. import errors as _errors
from ..storage import stored_values as _sv
from .. import message_templates_zh as _mt


def active_notes(connection):
    return [
        {_mt.MT_MEMORY_CONTEXT_PROTOCOL_005: created, _sv.SV_DELIVERY_KIND_LABEL_003: content}
        for created, content in reversed(connection.execute(
            """SELECT created_at, content FROM agent_note WHERE revoked = 0 AND review_pending = 0
               ORDER BY id DESC LIMIT 8"""
        ).fetchall())
    ]


CATEGORY_HEADER = re.compile(r"^【([^】\r\n]+)】[ \t]*$", re.M)
ENTRY_HEADER = re.compile(r"^[ \t]*(\d+)[.．、](?!\d)[ \t]*", re.M)


def category_sections(memory):
    headers = list(CATEGORY_HEADER.finditer(memory))
    return [
        (header[1], header.end(), headers[index + 1].start() if index + 1 < len(headers) else len(memory))
        for index, header in enumerate(headers)
    ]


def numbered_memory(memory):
    for _, start, end in reversed(category_sections(memory)):
        body = memory[start:end].strip()
        if body and not ENTRY_HEADER.search(body):
            paragraphs = re.split(r"\n[ \t]*\n+", body)
            numbered = "\n\n".join(f"{index}. {part}" for index, part in enumerate(paragraphs, 1))
            memory = memory[:start] + "\n\n" + numbered + ("\n\n" if end < len(memory) else "") + memory[end:]
    return memory


def memory_plan(memory, proposal):
    if _mt.MT_FLOW_MEMORY_PARSE_ERROR_KEY_001 in proposal:
        raise _errors.make_error(ValueError, "memory_memory_plan_l45", _sv.SV_TPL_PASSTHROUGH, detail=str(proposal[_mt.MT_FLOW_MEMORY_PARSE_ERROR_KEY_001]))
    operation, category, replacement, reason = (
        proposal.get(key) for key in (_mt.MT_MEMORY_CONTEXT_PROTOCOL_007, _mt.MT_MEMORY_CONTEXT_PROTOCOL_004, _mt.MT_MEMORY_SUBMISSION_SCHEMA_002, _mt.MT_MEMORY_SUBMISSION_SCHEMA_003)
    )
    if operation not in (_sv.SV_MEMORY_SUBMISSION_SCHEMA_001, _mt.MT_MEMORY_SUBMISSION_SCHEMA_001):
        raise _errors.make_error(ValueError, "memory_memory_plan_l48", _sv.SV_MEMORY_REQUEST_DETAIL_003)
    if not all(isinstance(x, str) and x.strip() for x in (category, replacement, reason)):
        raise _errors.make_error(ValueError, "memory_memory_plan_l50", _sv.SV_MEMORY_REQUEST_DETAIL_011)
    replacement = replacement.strip()
    if CATEGORY_HEADER.search(replacement) or ENTRY_HEADER.search(replacement):
        raise _errors.make_error(ValueError, "memory_memory_plan_l53", _sv.SV_MEMORY_REQUEST_DETAIL_006)
    available_sections = category_sections(memory)
    sections = [section for section in available_sections if section[0] == category]
    if len(sections) != 1:
        if sections:
            raise _errors.make_error(ValueError, "memory_memory_plan_l58", _sv.SV_TPL_MEMORY_009, category=category)
        names = "、".join(f"【{name}】" for name in dict.fromkeys(section[0] for section in available_sections))
        raise _errors.make_error(ValueError, "memory_memory_plan_l60", _sv.SV_TPL_MEMORY_010, category=category, p3=names or _sv.SV_FLOW_EMPTY_PLACEHOLDER_001)
    _, start, end = sections[0]
    section = memory[start:end]
    entries = list(ENTRY_HEADER.finditer(section))
    if operation == _sv.SV_MEMORY_SUBMISSION_SCHEMA_001:
        number = max((int(entry[1]) for entry in entries), default=0) + 1
        original = ""
        tail = "\n\n" if end < len(memory) else ""
        updated = memory[:start] + (section.rstrip() or "\n").rstrip() + f"\n\n{number}. {replacement}" + tail + memory[end:]
    else:
        number = proposal.get(_mt.MT_MODEL_CONTEXT_PROTOCOL_049)
        if type(number) is not int or number < 1:
            raise _errors.make_error(ValueError, "memory_memory_plan_l72", _sv.SV_MEMORY_REQUEST_DETAIL_015)
        matches = [(index, entry) for index, entry in enumerate(entries) if int(entry[1]) == number]
        if len(matches) != 1:
            numbers = sorted({int(entry[1]) for entry in entries})
            if not matches:
                if numbers == list(range(1, len(numbers) + 1)) and numbers:
                    valid = f"1–{numbers[-1]}"
                else:
                    valid = "、".join(map(str, numbers)) or _sv.SV_FLOW_EMPTY_PLACEHOLDER_001
                raise _errors.make_error(ValueError, "memory_memory_plan_l81", _sv.SV_TPL_MEMORY_011, number=number, category=category, valid=valid, p7=len(entries))
            raise _errors.make_error(ValueError, "memory_memory_plan_l84", _sv.SV_TPL_MEMORY_012, number=number, category=category)
        index, entry = matches[0]
        stop = entries[index + 1].start() if index + 1 < len(entries) else len(section)
        current = section[entry.end():stop]
        original = current.strip()
        if replacement == original:
            raise _errors.make_error(ValueError, "memory_memory_plan_l90", _sv.SV_MEMORY_REQUEST_DETAIL_016)
        suffix = current[len(current.rstrip()):]
        updated = memory[:start + entry.end()] + replacement + suffix + memory[start + stop:]
    if len(updated) > MEMORY_LIMIT:
        raise _errors.make_error(ValueError, "memory_memory_plan_l94", _sv.SV_MEMORY_REQUEST_DETAIL_017)
    return original, replacement, _sv.SV_TPL_MEMORY_013.format(category=category, number=number), updated


def memory_version(memory):
    return hashlib.sha256(memory.encode("utf-8")).hexdigest()[:12]


def memory_snapshot(memory, now=None):
    return {
        _sv.SV_PROGRAM_STATUS_STORED_010: memory_version(memory),
        _sv.SV_PROGRAM_STATUS_STORED_035: (now or datetime.now()).isoformat(sep=" ", timespec="seconds"),
        _mt.MT_MEMORY_CONTEXT_PROTOCOL_006: {
            name: len(ENTRY_HEADER.findall(memory[start:end]))
            for name, start, end in category_sections(memory)
        },
    }


def archive_memory_request(connection, number, archived=True):
    with connection:
        return connection.execute(
            _sv.SV_SQL_DDL_042,
            (int(archived), number),
        ).rowcount == 1


def stage_memory_request(connection, proposal):
    current = long_term_memory(connection)
    original = replacement = updated = detail = ""
    operation = str(proposal.get(_mt.MT_MEMORY_CONTEXT_PROTOCOL_007) or _sv.SV_MEMORY_REQUEST_STORED_003)[:40]
    category = str(proposal.get(_mt.MT_MEMORY_CONTEXT_PROTOCOL_004) or _sv.SV_MEMORY_REQUEST_STORED_003)[:120]
    index = _sv.SV_MEMORY_REQUEST_STORED_002 if operation == _sv.SV_MEMORY_SUBMISSION_SCHEMA_001 else str(proposal.get(_mt.MT_MODEL_CONTEXT_PROTOCOL_049, _sv.SV_MEMORY_REQUEST_STORED_008))[:40]
    target = f"【{category}】" + (_sv.SV_TPL_MEMORY_014.format(index=index) if index not in (_sv.SV_MEMORY_REQUEST_STORED_008, _sv.SV_MEMORY_REQUEST_STORED_002) else _sv.SV_MEMORY_REQUEST_STORED_001)
    reason = proposal.get(_mt.MT_MEMORY_SUBMISSION_SCHEMA_003, "")
    status = _sv.SV_MEMORY_REQUEST_STORED_014
    try:
        original, replacement, target, updated = memory_plan(current, proposal)
    except ValueError as error:
        status, detail = _sv.SV_MODEL_CONTEXT_PROTOCOL_004, str(error)
        replacement = str(proposal.get(_mt.MT_MEMORY_SUBMISSION_SCHEMA_002) or "")[:MEMORY_LIMIT]
    return connection.execute(
        """INSERT INTO memory_request
           (original, replacement, reason, base_memory, status, detail, target, planned_memory,
            created_at, operation, category, requested_index)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (original, replacement, str(reason)[:1500], current, status, detail, target, updated,
         datetime.now().isoformat(sep=" ", timespec="seconds"), operation, category, index),
    ).lastrowid


def decide_memory_request(connection, number, approve):
    with connection:
        row = connection.execute(
            _sv.SV_SQL_DDL_017, (number,)
        ).fetchone()
        if row is None:
            return _sv.SV_MEMORY_REQUEST_STORED_005
        base, updated = row
        status, detail = _sv.SV_APPROVAL_STATUS_001, ""
        if approve:
            if not updated:
                status, detail = _sv.SV_MEMORY_REQUEST_STORED_012, _sv.SV_MEMORY_REQUEST_STORED_006
            elif long_term_memory(connection) != base:
                status, detail = _sv.SV_MEMORY_REQUEST_STORED_004, _sv.SV_MEMORY_REQUEST_STORED_013
            else:
                connection.execute("""
                    INSERT INTO long_term_memory (id, content) VALUES (1, ?)
                    ON CONFLICT(id) DO UPDATE SET content=excluded.content
                """, (updated,))
                status, detail = _sv.SV_MEMORY_REQUEST_STORED_011, _sv.SV_TPL_MEMORY_015.format(p1=memory_version(updated))
        connection.execute("UPDATE memory_request SET status=?, detail=? WHERE id=?",
                           (status, detail, number))
        return status


def reject_invalid_request(connection, number):
    with connection:
        return connection.execute(
            _sv.SV_SQL_DDL_028, (number,)
        ).rowcount == 1


def memory_receipts(connection):
    keys = (_mt.MT_MODEL_CONTEXT_PROTOCOL_049, _sv.SV_MODEL_CONTEXT_PROTOCOL_003, _mt.MT_MEMORY_CONTEXT_PROTOCOL_001, _mt.MT_MEMORY_CONTEXT_PROTOCOL_003, _mt.MT_MEMORY_CONTEXT_PROTOCOL_005, _mt.MT_MEMORY_CONTEXT_PROTOCOL_007, _mt.MT_MEMORY_CONTEXT_PROTOCOL_004, _mt.MT_MEMORY_CONTEXT_PROTOCOL_002)
    return [dict(zip(keys, row)) for row in connection.execute(
        _sv.SV_SQL_DDL_035
    )]


def long_term_memory(connection):
    row = connection.execute(
        "SELECT content FROM long_term_memory WHERE id = 1"
    ).fetchone()
    return numbered_memory(row[0] if row else DEFAULT_MEMORY)


def save_memory(connection, content):
    with connection:
        connection.execute("""
            INSERT INTO long_term_memory (id, content) VALUES (1, ?)
            ON CONFLICT(id) DO UPDATE SET content = excluded.content
        """, (content,))


def has_pending_memory_request(connection):
    return connection.execute(
        _sv.SV_SQL_DDL_046
    ).fetchone()


def list_memory_requests(connection, mode):
    return connection.execute(_sv.SV_SQL_DDL_013, (mode, mode)).fetchall()
