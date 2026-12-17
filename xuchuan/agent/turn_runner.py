"""The turn runner: model calls, tool rounds and the reply worker."""
from contextlib import closing
import hashlib
import json
import os
import queue
import re
import sqlite3
import time
from uuid import uuid4

from xuchuan.domain import submission_guidance as guidance

from .. import config
from ..config import MODEL, PROTOCOL_RULES, RELEASE_SUMMARY, URL
from ..domain.archive import latest_requirements
from ..domain.integrity import release_integrity
from ..domain.memory import active_notes, long_term_memory, memory_receipts, memory_snapshot
from ..domain.notes import last_note_receipt
from ..domain.outputs import previous_output_receipt
from ..domain.security_log import (
    delivery_marker,
    describe_file_identity,
    file_path_key,
    local_clock,
    mark_delivered,
    model_security_log,
)
from ..domain.settings import desktop_limits, record_usage, requested_reasoning_effort
from ..domain.submissions import (
    BLOCK_LABELS,
    REQUIREMENTS_READ,
    REQUIREMENTS_WARNING_PREFIX,
    next_requirements_id,
    parse_reply_outputs,
    reply_block_spans,
    submission_problem,
)
from ..domain.turns import ResponseTooLarge, TurnResult
from ..text_safety import redact_data, redact_secrets, replace_lone_surrogates
from ..shared import AttachmentError, CallableApprover, LOCAL_TOOLS, TurnContext
from ..outbound.transport import HTTP_ERRORS, NETWORK_ERRORS, api_error_message, request_api
from ..tools.local_files import (
    FileReadLedger,
    ReadGrant,
    call_local_tool,
    missing_file_approval,
    route_file_result,
    upload_attachment,
)
from ..tools.search import public_search
from .context import (
    REFERENCE_FILES,
    recent_history,
    record_reference_result,
    redact_inline_quotes,
    reference_snapshot,
    task_progress,
)
from ..storage import stored_values as _sv
from . import protocol_zh as _pz
from .. import errors as _errors
from .. import message_templates_zh as _mt


MAX_TOOL_ROUNDS = 6


class QueueApprover:
    """Queue-backed approver used by the desktop worker off the GUI thread."""

    def __init__(self, results, timeout=180):
        self.results = results
        self.timeout = timeout

    def _ask(self, kind, content, denied):
        decision = queue.Queue(maxsize=1)
        deadline = time.monotonic() + self.timeout
        self.results.put((kind, (content, decision, deadline)))
        try:
            return decision.get(timeout=max(0, deadline - time.monotonic()))
        except queue.Empty:
            return denied

    def approve_files(self, items):
        return self._ask("file_approval", items, set())

    def approve_outbound(self, descriptor):
        return self._ask("outbound_approval", descriptor, False) is True


def model_response(payload, key, directory=None, approve_file=None, audit_file=None, usage_callback=None, file_ledger=None, first_response=None, *, turn_context=None, opener=None):
    uploaded, approved, usage, local_events = {}, {}, {}, []
    for step in range(MAX_TOOL_ROUNDS + 1):
        data = request_api(URL, payload, key, turn_context=turn_context, opener=opener)
        if step == 0 and first_response:
            first_response()
        if usage_callback:
            usage_callback(data.get("usage") or {})
        message = data["choices"][0]["message"]
        for name, value in (data.get("usage") or {}).items():
            if type(value) is int:
                usage[name] = usage.get(name, 0) + value
        calls = message.get("tool_calls") or []
        if not calls:
            data["local_events"] = local_events
            data["usage"] = usage
            return data
        if step == MAX_TOOL_ROUNDS or len(calls) > 12:
            raise _errors.make_error(AttachmentError, "turn_runner_model_response_l107", _mt.MT_TPL_TURN_RUNNER_001, MAX_TOOL_ROUNDS=MAX_TOOL_ROUNDS)
        turn = {"role": "assistant", "content": message.get("content"), "tool_calls": calls}
        for field in ("reasoning_content", "server_tool_calls"):
            if field in message:
                turn[field] = message[field]
        payload["messages"].append(turn)
        prepared, pending, pending_requests = {}, {}, {}
        for call in calls:
            function = call["function"]
            if directory is None or function["name"] != "read_agent_file":
                continue
            arguments = function["arguments"]
            call_id = str(call.get("id") or uuid4().hex[:12])
            candidate = call_local_tool(directory, key, "read_agent_file", arguments,
                                        uploaded, approve_file, approved, audit_file,
                                        prepare=True, planned=pending, request_id=call_id, ledger=file_ledger,
                                        turn_context=turn_context, opener=opener)
            prepared[call_id] = candidate
            if isinstance(candidate, ReadGrant):
                pending.setdefault(candidate.scope, candidate)
            elif isinstance(candidate, tuple):
                pending.setdefault(candidate[0], candidate)
                if candidate[0] not in pending_requests:
                    try:
                        first_offset = json.loads(arguments).get('offset', 0)
                    except (ValueError, TypeError):
                        first_offset = 0
                    pending_requests[candidate[0]] = (call_id, first_offset)
        prompt_requested = bool(pending and approve_file)
        if file_ledger is not None:
            selected = approve_file([
                (grant.scope, missing_file_approval(grant.previous)) for grant in pending.values()
            ]) if prompt_requested else None
            file_ledger.apply(directory, pending.values(), selected)
            prompted_ids = {grant.request_id for grant in pending.values()} if prompt_requested else set()
        else:
            selected = approve_file([(item[0], item[1]) for item in pending.values()]) if prompt_requested else set()
            prompted_ids = {request_id for request_id, _ in pending_requests.values()} if prompt_requested else set()
            for path, _, identity, decision_id, previous in pending.values():
                allowed = path in selected
                approved[path] = (allowed, identity, decision_id, previous)
                request_id, first_offset = pending_requests[path]
                asked_again = bool(prompt_requested and previous and type(first_offset) is int and first_offset > 0)
                if audit_file and (allowed or asked_again):
                    audit_file({_sv.SV_FLOW_FILE_SECURITY_EVENT_001: path.relative_to(directory.resolve()).as_posix(),
                                _sv.SV_FILE_SECURITY_EVENT_SCHEMA_012: _sv.SV_FILE_SECURITY_EVENT_SCHEMA_019 if allowed else _sv.SV_FILE_SECURITY_EVENT_SCHEMA_002,
                                _sv.SV_MODEL_CONTEXT_PROTOCOL_006: _sv.SV_FILE_SECURITY_EVENT_SCHEMA_030 if allowed else _sv.SV_FILE_SECURITY_EVENT_SCHEMA_021,
                                _sv.SV_FILE_SECURITY_EVENT_SCHEMA_001: file_path_key(path), _sv.SV_FILE_SECURITY_EVENT_SCHEMA_031: decision_id,
                                _sv.SV_FILE_SECURITY_EVENT_SCHEMA_005: describe_file_identity(identity) if allowed else None,
                                _sv.SV_FILE_SECURITY_EVENT_SCHEMA_033: describe_file_identity(identity),
                                _sv.SV_FILE_SECURITY_EVENT_SCHEMA_007: request_id, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_036: first_offset,
                                _sv.SV_FILE_SECURITY_EVENT_SCHEMA_013: _sv.SV_FILE_SECURITY_EVENT_SCHEMA_035 if asked_again else None})
        file_parts = []
        for call in calls:
            function = call["function"]
            call_id = str(call.get("id") or uuid4().hex[:12])
            cached = prepared.get(call_id) if function["name"] == "read_agent_file" else None
            if function["name"] == guidance.VERIFY and turn_context is not None:
                result = guidance.verify(turn_context.connection, config.DATABASE.parent, turn_context.execution, function["arguments"])
            elif directory is None:
                result = json.dumps({_sv.SV_FLOW_TOOL_RESULT_ERROR_KEY_001: _pz.PZ_TOOL_LOOP_MODEL_PROTOCOL_001}, ensure_ascii=False)
            else:
                result = cached if isinstance(cached, str) else call_local_tool(
                    directory, key, function["name"], function["arguments"], uploaded,
                    approve_file, approved, audit_file, request_id=call_id,
                    requested_approval=call_id in prompted_ids, ledger=file_ledger,
                    turn_context=turn_context, opener=opener)
            failed = False
            if isinstance(result, str):
                try:
                    parsed = json.loads(result)
                    failed = isinstance(parsed, dict) and _sv.SV_FLOW_TOOL_RESULT_ERROR_KEY_001 in parsed
                except ValueError:
                    pass
            local_events.append({_sv.SV_TURN_STORED_RECORD_012: function["name"], _sv.SV_MODEL_CONTEXT_PROTOCOL_006: _sv.SV_FLOW_TOOL_RUN_OUTCOME_001 if failed else _sv.SV_FLOW_TOOL_RUN_OUTCOME_002})
            text, files = route_file_result(result)
            file_parts.extend(files)
            payload["messages"].append({
                "role": "tool", "tool_call_id": call["id"], "content": text,
            })
        if file_parts:
            payload["messages"].append({
                "role": "user",
                "content": [{"type": "text", "text": _pz.PZ_TOOL_LOOP_MODEL_PROTOCOL_003}]
                           + file_parts,
            })


def ask_model(connection, key, question, thinking=True, search=None, quote="", attachments=(), directory=None,
              approve_file=None, approve_outbound=None, guidance_selection=None, report_state=None, notify_integrity=None,
              *, approver=None, notify_audit=None, opener=None):
    registry = guidance.active(connection)
    round_id = uuid4().hex
    try:
        snapshots, state = guidance.freeze(registry, guidance_selection is not None, guidance_selection)
    except ValueError as error:
        guidance.event(connection, round_id, _sv.SV_GUIDANCE_EVENT_KIND_001, str(error))
        raise _errors.wrap_error(AttachmentError, error) from error
    check_snapshots = guidance.approved_snapshots(registry, guidance_selection)
    execution = guidance.Turn(config.VERSION, round_id, snapshots, state, [], check_snapshots)
    if approver is not None:
        active_approver = approver
    elif approve_outbound is not None:
        active_approver = CallableApprover(approve_outbound, approve_file)
    else:
        active_approver = None
    active_approve_file = approve_file if approve_file is not None else (
        active_approver.approve_files if active_approver is not None else None
    )
    turn_context = TurnContext(
        connection=connection,
        execution=execution,
        report_state={} if report_state is None else report_state,
        notify_integrity=notify_integrity,
        approver=active_approver,
        notify_audit=notify_audit,
        opener=opener,
    )
    return _ask_model(connection, key, question, thinking, search, quote, attachments, directory,
                      active_approve_file, turn_context=turn_context, opener=opener)


def _build_turn_payload(connection, key, question, thinking, search, quote, attachments, directory,
                        *, turn_context=None, opener=None):
    effort = requested_reasoning_effort(thinking)
    search_status, search_results = public_search(connection, key, search, turn_context=turn_context, opener=opener) if search else ("", [])
    count, budget, _ = desktop_limits(connection)
    recent, history_notice = recent_history(connection, count, budget, key)
    current_memory = long_term_memory(connection)
    memory_trace = memory_snapshot(current_memory)
    events, event_cursor = model_security_log(connection, question.strip() in {_pz.PZ_MODEL_CONTEXT_PROTOCOL_005, _pz.PZ_MODEL_CONTEXT_PROTOCOL_030})
    round_id = turn_context.execution.round_id if turn_context is not None else uuid4().hex[:8]
    include_release = delivery_marker(connection, "release", "") != config.VERSION
    context = {
        _pz.PZ_MODEL_CONTEXT_PROTOCOL_007: local_clock(connection),
        _pz.PZ_MODEL_CONTEXT_PROTOCOL_031: current_memory,
        _pz.PZ_MODEL_CONTEXT_PROTOCOL_017: memory_trace,
        _pz.PZ_MODEL_CONTEXT_PROTOCOL_041: active_notes(connection),
        _pz.PZ_MODEL_CONTEXT_PROTOCOL_002: last_note_receipt(connection),
        _pz.PZ_MODEL_CONTEXT_PROTOCOL_009: [
            {_mt.MT_MODEL_CONTEXT_PROTOCOL_049: number, _sv.SV_MODEL_CONTEXT_PROTOCOL_003: status} for number, status in connection.execute(_sv.SV_SQL_DDL_048)
        ],
        _pz.PZ_MODEL_CONTEXT_PROTOCOL_008: task_progress(connection),
        _pz.PZ_MODEL_CONTEXT_PROTOCOL_033: config.VERSION,
        "Next requirements list ID": next_requirements_id(connection),
        _pz.PZ_MODEL_CONTEXT_PROTOCOL_011: memory_receipts(connection),
        _pz.PZ_MODEL_CONTEXT_PROTOCOL_028: question,
    }
    reference_conflicts = {}
    reference_entries, unchanged_references = reference_snapshot(connection, reference_conflicts, REFERENCE_FILES[:1])
    references = [entry for _, entry in reference_entries]
    if references:
        context["Approved-send reference files"] = references
    previous_receipt = previous_output_receipt(connection)
    if previous_receipt.get(_sv.SV_MODEL_CONTEXT_PROTOCOL_005) or previous_receipt.get(_sv.SV_MODEL_CONTEXT_PROTOCOL_004) or previous_receipt.get(_sv.SV_MODEL_CONTEXT_PROTOCOL_002):
        context["Previous output receipt"] = previous_receipt
    if history_notice:
        context[_pz.PZ_MODEL_CONTEXT_PROTOCOL_032] = history_notice
    if question.strip() in REQUIREMENTS_READ:
        context[_pz.PZ_MODEL_CONTEXT_PROTOCOL_004] = latest_requirements(connection)
    published, status = release_integrity()
    context[_pz.PZ_MODEL_CONTEXT_PROTOCOL_035] = status if published else _pz.PZ_MODEL_CONTEXT_PROTOCOL_038 + status
    context[_pz.PZ_MODEL_CONTEXT_PROTOCOL_006] = events or [_pz.PZ_MODEL_CONTEXT_PROTOCOL_019]
    if include_release:
        context[_pz.PZ_MODEL_CONTEXT_PROTOCOL_024] = RELEASE_SUMMARY
    if search_status:
        context[_pz.PZ_MODEL_CONTEXT_PROTOCOL_037] = {_sv.SV_MODEL_CONTEXT_PROTOCOL_005: search_status, _sv.SV_MODEL_CONTEXT_PROTOCOL_006: search_results}
    if quote:
        context[_pz.PZ_MODEL_CONTEXT_PROTOCOL_050] = quote
    if attachments:
        context[_pz.PZ_MODEL_CONTEXT_PROTOCOL_022] = [path.name for path in attachments]
    safe_context = redact_data(context, key)
    safe_context[_pz.PZ_MODEL_CONTEXT_PROTOCOL_048] = [
        {_pz.PZ_MODEL_CONTEXT_PROTOCOL_046: redact_secrets(speaker, key), _pz.PZ_MODEL_CONTEXT_PROTOCOL_020: message}
        for _, speaker, message, _ in recent
    ]
    safe_context[_pz.PZ_MODEL_CONTEXT_PROTOCOL_028] = redact_inline_quotes(question, key)
    context_text = json.dumps(safe_context, ensure_ascii=False)
    user_content = context_text
    if attachments:
        user_content = [{"type": "text", "text": context_text}]
        user_content.extend(upload_attachment(key, path, turn_context=turn_context, opener=opener) for path in attachments)
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": PROTOCOL_RULES},
            {"role": "user", "content": user_content},
        ],
        "reasoning_effort": effort,
        "max_tokens": 7200 if effort == "none" else 65_536,
    }
    payload["tools"] = ([*LOCAL_TOOLS] if directory is not None else []) + [guidance.TOOL]
    file_ledger = FileReadLedger(connection, round_id) if directory is not None else None
    redacted_refs = [entry["filename"] for entry in references
                     if redact_secrets(entry["content"], key) != entry["content"]]
    return (payload, round_id, search_status, search_results, history_notice, memory_trace,
            event_cursor, include_release, reference_conflicts, reference_entries,
            unchanged_references, redacted_refs, file_ledger)


def _execute_turn_model(connection, payload, key, directory, approve_file, round_id, file_ledger,
                        reference_entries, unchanged_references, redacted_refs,
                        *, turn_context=None, opener=None):
    def reference_delivery():
        record_reference_result(connection, round_id, reference_entries, unchanged_references, redacted_refs)

    return model_response(payload, key, directory, approve_file,
                          file_ledger.audit if file_ledger is not None else None,
                          lambda usage: record_usage(connection, usage), file_ledger,
                          reference_delivery if reference_entries or unchanged_references else None,
                          turn_context=turn_context, opener=opener)


def _parse_and_validate_reply(connection, data, key, round_id, *, turn_context=None):
    choice = data["choices"][0]
    message = choice["message"]
    # A77: replace lone surrogates where the reply text is first handled, so redaction, storage
    # and the A102 parsed-text hash all see the same text.
    content, replaced = replace_lone_surrogates(message.get("content") or "")
    reasoning_text, reasoning_replaced = replace_lone_surrogates(message.get("reasoning_content") or "")
    reply = redact_secrets(content, key).strip()
    reasoning = redact_secrets(reasoning_text, key).strip()
    finish_reason = choice.get("finish_reason")
    last_reply = turn_context.execution.last_reply if turn_context is not None else None
    reply_audit = {
        "turn_id": round_id, "request_id": last_reply[0] if last_reply else None,
        "response_sha256": last_reply[1] if last_reply else None,
        "parsed_sha256": hashlib.sha256(reply.encode("utf-8")).hexdigest(),
        "lone_surrogates_replaced": replaced + reasoning_replaced,
    }
    spans = list(reply_block_spans(reply))
    reply, accepted, failures = parse_reply_outputs(reply, finish_reason, spans)
    block_labels = [BLOCK_LABELS[kind] for span in spans for kind in span[3]]
    requirements_text, archive_warning, appendix, original_note = "", "", "", ""
    note, proposal, original_memory_blocks = None, [], []
    for kind, content, original in accepted:
        if kind == _sv.SV_DELIVERY_KIND_LABEL_001:
            problem = submission_problem(connection, kind, content, check_format=True)
            if problem:
                failures.append((kind, problem, original))
            else:
                requirements_text = content
        elif kind == _sv.SV_DELIVERY_KIND_LABEL_003:
            note, original_note = content, original
        elif kind == _sv.SV_DELIVERY_KIND_LABEL_002:
            proposal.append(content)
            original_memory_blocks.append(original)
        else:
            problem = submission_problem(connection, kind, content, check_format=True)
            if problem:
                failures.append((kind, problem, original))
            else:
                appendix = content
    if failures or accepted:
        reply = reply or _sv.SV_SUBMISSION_FAILURE_REASON_011
    archive_warning = "；".join(
        reason if _sv.SV_SUBMISSION_FAILURE_REASON_024 in reason else reason + _sv.SV_SUBMISSION_FAILURE_REASON_018
        for kind, reason, _ in failures if kind == _sv.SV_DELIVERY_KIND_LABEL_001
    )
    return (reply, reasoning, finish_reason, replaced, reasoning_replaced, reply_audit, note,
            proposal, requirements_text, archive_warning, appendix, original_note,
            original_memory_blocks, failures, block_labels)


def _assemble_program_status(search_status, search_results, directory, file_ledger, round_id,
                             local_events, replaced, reasoning_replaced, history_notice,
                             archive_warning, reference_conflicts, memory_trace, *, turn_context=None):
    program = []
    if search_status:
        program.append(search_status)
    if directory is not None:
        confirmations, approvals = file_ledger.counts()
        program.append(_sv.SV_TPL_TURN_RUNNER_002.format(round_id=round_id, confirmations=confirmations, approvals=approvals))
        program.append(_sv.SV_TPL_TURN_RUNNER_003.format(p1=len(local_events)))
        for index, entry in enumerate(local_events, 1):
            program.append(f"  {index}. {entry[_sv.SV_TURN_STORED_RECORD_012]}：{entry[_sv.SV_MODEL_CONTEXT_PROTOCOL_006]}")
    if replaced or reasoning_replaced:
        program.append(_sv.SV_TPL_TURN_RUNNER_004.format(p1=replaced + reasoning_replaced, replaced=replaced, reasoning_replaced=reasoning_replaced))
    if turn_context is not None:
        records = turn_context.execution.records
        program.extend(records)
        if directory is None and local_events:
            program.append(_sv.SV_TPL_TURN_RUNNER_005.format(p1=len(local_events)))
    if not program:
        program.append(_sv.SV_PROGRAM_STATUS_STORED_007)
    if history_notice:
        program.append(_sv.SV_PROGRAM_STATUS_STORED_014 + history_notice)
    if archive_warning:
        program.append(REQUIREMENTS_WARNING_PREFIX + archive_warning)
    for filename, reason in reference_conflicts.items():
        program.append(_sv.SV_TPL_TURN_RUNNER_006.format(filename=filename, reason=reason))
    status = "\n".join(program)
    before, delimiter, sources = status.partition(_sv.SV_PROGRAM_STATUS_STORED_036)
    trace = (_sv.SV_TPL_TURN_RUNNER_007.format(p1=memory_trace[_sv.SV_PROGRAM_STATUS_STORED_010], p3=memory_trace[_sv.SV_PROGRAM_STATUS_STORED_035]))
    status = before + "\n" + trace + (delimiter + sources if delimiter else "")
    if search_results:
        status += _sv.SV_PROGRAM_STATUS_STORED_036 + "\n".join(
            _sv.SV_TPL_TURN_RUNNER_008.format(p1=item[_sv.SV_FLOW_SEARCH_RESULT_FIELD_002]) + " / ".join(f"{lang} {url}" for lang, url in item[_sv.SV_PROGRAM_STATUS_STORED_017].items())
            if item.get(_sv.SV_PROGRAM_STATUS_STORED_017) else f"• {item[_sv.SV_FLOW_SEARCH_RESULT_FIELD_002]}：{item[_sv.SV_FLOW_SEARCH_RESULT_FIELD_001]}"
            for item in search_results)
    return status


def _ask_model(connection, key, question, thinking=True, search=None, quote="", attachments=(), directory=None, approve_file=None, *, turn_context=None, opener=None):
    (payload, round_id, search_status, search_results, history_notice, memory_trace,
     event_cursor, include_release, reference_conflicts, reference_entries,
     unchanged_references, redacted_refs, file_ledger) = _build_turn_payload(
        connection, key, question, thinking, search, quote, attachments, directory,
        turn_context=turn_context, opener=opener,
    )
    data = _execute_turn_model(
        connection, payload, key, directory, approve_file, round_id, file_ledger,
        reference_entries, unchanged_references, redacted_refs,
        turn_context=turn_context, opener=opener,
    )
    (reply, reasoning, finish_reason, replaced, reasoning_replaced, reply_audit, note,
     proposal, requirements_text, archive_warning, appendix, original_note,
     original_memory_blocks, failures, block_labels) = _parse_and_validate_reply(
        connection, data, key, round_id, turn_context=turn_context,
    )
    local_events = data.get("local_events", [])
    status = _assemble_program_status(
        search_status, search_results, directory, file_ledger, round_id, local_events,
        replaced, reasoning_replaced, history_notice, archive_warning, reference_conflicts,
        memory_trace, turn_context=turn_context,
    )
    mark_delivered(connection, "file_events", event_cursor)
    if include_release:
        mark_delivered(connection, "release", config.VERSION)
    return TurnResult(
        reply=reply,
        usage=data.get("usage") or {},
        finish_reason=finish_reason,
        note=note,
        reasoning=reasoning,
        proposal=proposal,
        program_status=status,
        blocked=0,
        local_tools=local_events,
        requirements=requirements_text,
        archive_warning=archive_warning,
        appendix=appendix,
        output_failures=failures,
        original_note=original_note,
        block_labels=block_labels,
        integrity_mismatch=bool(turn_context is not None and turn_context.execution.last_report and any(
            row["status"] == _sv.SV_GUIDANCE_INTEGRITY_STATUS_001 for row in turn_context.execution.last_report[0])),
        original_memory_blocks=original_memory_blocks,
        reply_audit=reply_audit,
        note_source="、".join(label for enabled, label in (
            (search_results, _sv.SV_TURN_STORED_RECORD_008), (directory is not None, _sv.SV_TURN_STORED_RECORD_019),
            (attachments, _sv.SV_TURN_STORED_RECORD_017)) if enabled),
    )


TRUSTED_TRACEBACK_FILES = (
    "xuchuan_desktop.pyw", "xuchuan/audit_trail.py", "xuchuan/domain/submission_guidance.py",
    "xuchuan/__init__.py", "xuchuan/config.py", "xuchuan/errors.py",
    "xuchuan/limits.py", "xuchuan/message_templates_zh.py", "xuchuan/text_safety.py",
    "xuchuan/domain/archive.py", "xuchuan/domain/integrity.py", "xuchuan/domain/memory.py",
    "xuchuan/domain/notes.py", "xuchuan/domain/outputs.py", "xuchuan/domain/security_log.py",
    "xuchuan/domain/settings.py", "xuchuan/domain/submissions.py", "xuchuan/domain/turns.py",
    "xuchuan/ui/ime_windows.py", "xuchuan/domain/program_record.py", "xuchuan/migrations.py",
    "xuchuan/storage/__init__.py", "xuchuan/storage/backup.py", "xuchuan/storage/db.py",
    "xuchuan/storage/stored_values.py",
    "xuchuan/shared.py", "xuchuan/outbound/__init__.py", "xuchuan/outbound/transport.py",
    "xuchuan/tools/__init__.py", "xuchuan/tools/local_files.py", "xuchuan/tools/search.py",
    "xuchuan/agent/__init__.py", "xuchuan/agent/context.py", "xuchuan/agent/protocol_zh.py",
    "xuchuan/agent/turn_runner.py",
    "xuchuan/ui/__init__.py",
    "xuchuan/ui/app.py",
    "xuchuan/ui/chat_view.py",
    "xuchuan/ui/dialogs/__init__.py",
    "xuchuan/ui/dialogs/archive.py",
    "xuchuan/ui/dialogs/backup.py",
    "xuchuan/ui/dialogs/guidance.py",
    "xuchuan/ui/dialogs/logs.py",
    "xuchuan/ui/dialogs/memory_notes.py",
    "xuchuan/ui/dialogs/settings.py",
    "xuchuan/ui/dialogs/turn.py",
    "xuchuan/ui/strings_zh.py",
    "xuchuan/ui/theme.py",
    "xuchuan/ui/widgets.py",
)


def request_reply(database, results, key, question, thinking, search=None, quote="", attachments=(), directory=None, guidance_selection=None, report_state=None, *, approver=None, opener=None, approval_timeout=180):
    """Read a snapshot and call DeepSeek off the GUI thread."""
    active_approver = approver if approver is not None else QueueApprover(results, timeout=approval_timeout)
    notify_audit = lambda notice: results.put(("audit_notice", notice))
    try:
        with closing(sqlite3.connect(database)) as connection:
            def report_integrity(files):
                results.put(("integrity", files))
            results.put(("reply", ask_model(connection, key, question, thinking, search, quote, attachments,
                                           directory, active_approver.approve_files, None, guidance_selection,
                                           report_state, report_integrity,
                                           approver=active_approver, notify_audit=notify_audit, opener=opener)))
    except HTTP_ERRORS as error:
        status = error.code
        detail = api_error_message(error, key)
        hints = {
            401: _mt.MT_WORKER_ERROR_UI_002,
            402: _mt.MT_WORKER_ERROR_UI_005,
            429: _mt.MT_WORKER_ERROR_UI_008,
        }
        explanation = hints.get(status) or detail or _mt.MT_WORKER_ERROR_UI_011
        results.put(("error", _errors.make_message("worker_http_error", _mt.MT_TPL_TURN_RUNNER_002, status=status, explanation=explanation)))
    except (AttachmentError, ResponseTooLarge) as error:
        results.put(("error", str(error)))
    except NETWORK_ERRORS:
        results.put(("error", _errors.make_message("worker_network_error", _mt.MT_WORKER_ERROR_UI_010)))
    except OSError:
        results.put(("error", _errors.make_message("worker_os_error", _mt.MT_WORKER_ERROR_UI_007)))
    except sqlite3.Error:
        results.put(("error", _errors.make_message("worker_db_error", _mt.MT_WORKER_ERROR_UI_006)))
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        results.put(("error", _errors.make_message("worker_parse_error", _mt.MT_WORKER_ERROR_UI_004)))
    except Exception as error:
        name = type(error).__name__
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,63}", name):
            name = "Exception"
        # Include only project-owned source names and line numbers, never exception text or paths.
        location = _mt.MT_WORKER_ERROR_UI_003
        trusted = {
            os.path.normcase(os.path.abspath(config.ENTRY_FILE.parent / filename)): filename
            for filename in TRUSTED_TRACEBACK_FILES
        }
        frame = error.__traceback__
        while frame is not None:
            source = os.path.normcase(os.path.abspath(frame.tb_frame.f_code.co_filename))
            filename = trusted.get(source)
            if filename:
                location = f"{filename}:{frame.tb_lineno}"
            frame = frame.tb_next
        results.put(("worker_error", (uuid4().hex, name, location)))
