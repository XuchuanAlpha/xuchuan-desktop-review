"""Outbound requests: approval, audit records and the single network call."""
import hashlib
import io
import json
import sqlite3
import textwrap
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from uuid import uuid4

from xuchuan import audit_trail
from xuchuan.domain import submission_guidance as guidance

from .. import config
from ..config import URL
from ..domain.security_log import record_local_problem
from ..domain.turns import RESPONSE_BYTE_LIMIT, ResponseTooLarge
from ..text_safety import redact_data, redact_secrets
from ..shared import (
    AttachmentError,
    LOCAL_TOOLS,
    SEARCH_URL,
    _clear_outbound_active,
    _mark_outbound_active,
)
from .. import errors as _errors
from ..storage import stored_values as _sv
from ..agent import protocol_zh as _pz
from .. import message_templates_zh as _mt


HTTP_ERRORS = (HTTPError,)
NETWORK_ERRORS = (URLError, TimeoutError)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise URLError("Redirect blocked: destination requires new approval")


def urlopen(request, timeout):
    # Native TLS verification and proxies are provided by urllib on both platforms.
    return build_opener(NoRedirect()).open(request, timeout=timeout)


def default_opener(request, timeout):
    # Resolve urlopen at call time so test and acceptance stand-ins continue to work.
    return urlopen(request, timeout=timeout)


def split_url(url):
    parsed = urlsplit(url)
    return (
        parsed.scheme,
        parsed.hostname,
        parsed.username,
        parsed.password,
        parsed.path,
        parsed.port,
        parse_qsl(parsed.query, keep_blank_values=True),
    )


def build_attachment_request(endpoint, body, key, boundary):
    return Request(
        endpoint,
        data=body,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
    )


def readable_preview(value):
    """Render nested values and JSON text with real, bounded physical lines."""
    def lines(item, depth=0):
        prefix = "  " * min(depth, 8)
        if isinstance(item, dict):
            for name, child in item.items():
                yield from textwrap.wrap(prefix + str(name) + ":", width=100) or [prefix]
                yield from lines(child, depth + 1)
        elif isinstance(item, list):
            for index, child in enumerate(item, 1):
                yield prefix + f"[{index}]"
                yield from lines(child, depth + 1)
        elif isinstance(item, str):
            # Context messages are themselves JSON; decode them for human reading.
            try:
                nested = json.loads(item) if item.lstrip().startswith(("{", "[")) else None
            except ValueError:
                nested = None
            if isinstance(nested, (dict, list)) and depth < 8:
                yield from lines(nested, depth + 1)
            else:
                for line in item.splitlines() or [""]:
                    yield from textwrap.wrap(line, width=100, initial_indent=prefix,
                                             subsequent_indent=prefix, replace_whitespace=False,
                                             drop_whitespace=False) or [prefix]
        else:
            yield prefix + json.dumps(item, ensure_ascii=False)
    return "\n".join(lines(value))


def outbound_descriptor(url, model, preview, key="", exact_body=None):
    """Prepare once on the request worker; hash original bytes, display redacted data."""
    raw = preview.encode("utf-8") if exact_body is None else exact_body
    try:
        payload = json.loads(preview)
    except ValueError:
        payload = None
    safe = redact_data(payload, key) if payload is not None else redact_secrets(preview, key)
    blocks = []
    tool_text = ""
    question_text = ""
    if isinstance(payload, dict) and isinstance(payload.get("messages"), list):
        for index, message in enumerate(payload["messages"]):
            encoded = json.dumps(message, ensure_ascii=True, sort_keys=True).encode("ascii")
            blocks.append({"index": index, "sha256": hashlib.sha256(encoded).hexdigest(),
                           "text": readable_preview(safe["messages"][index])})
        metadata = {name: value for name, value in safe.items() if name != "messages"}
        if payload.get("tools") in (LOCAL_TOOLS, [*LOCAL_TOOLS, guidance.TOOL], [guidance.TOOL]):
            tool_text = readable_preview({"tools": metadata.pop("tools")})
        for message in safe["messages"]:
            if not isinstance(message, dict) or message.get("role") != "user":
                continue
            content = message.get("content")
            if isinstance(content, list) and content and isinstance(content[0], dict):
                content = content[0].get("text")
            if isinstance(content, str) and content.startswith("{"):
                try:
                    context = json.loads(content)
                except ValueError:
                    continue
                if isinstance(context, dict) and isinstance(context.get(_pz.PZ_MODEL_CONTEXT_PROTOCOL_028), str):
                    question_text = readable_preview(context[_pz.PZ_MODEL_CONTEXT_PROTOCOL_028])
                    break
    else:
        metadata = safe
    return {"endpoint": url, "model": model, "sha256": hashlib.sha256(raw).hexdigest(),
            "size_bytes": len(raw), "preview": json.dumps(safe, ensure_ascii=False),
            "metadata_text": readable_preview(metadata), "blocks": blocks,
            "tool_text": tool_text, "question_text": question_text}


def outbound_sections(descriptor, approved):
    """Index binding exposes moves and duplicate insertions; never reuses send consent."""
    sections = []
    question = descriptor.get("question_text")
    if question:
        sections.append((False, _errors.make_message(
            "outbound_section_question", _mt.MT_OUTBOUND_PREVIEW_UI_006 + "{question}\n\n", question=question,
        )))
    sections.append((False, descriptor["metadata_text"] + "\n\n"))
    hidden = []
    for block in descriptor["blocks"]:
        identity = (block["index"], block["sha256"])
        if identity in approved:
            hidden.append(block)
        else:
            sections.append((False, _errors.make_message(
                "outbound_section_new_block", _mt.MT_TPL_TRANSPORT_023, p1=block["index"] + 1, p3=block["text"],
            )))
    details = [
        _errors.make_message(
            "outbound_section_hidden_block", _mt.MT_TPL_TRANSPORT_024, p1=block["index"] + 1, p3=block["text"],
        )
        for block in hidden
    ]
    has_tools = bool(descriptor.get("tool_text"))
    if has_tools:
        details.append(descriptor["tool_text"])
    if hidden and has_tools:
        summary = _errors.make_message(
            "outbound_section_summary_hidden_and_tools",
            _mt.MT_TPL_TRANSPORT_025 + _mt.MT_OUTBOUND_PREVIEW_UI_002 + _mt.MT_OUTBOUND_PREVIEW_UI_005,
            p0=len(hidden),
        )
    elif hidden:
        summary = _errors.make_message("outbound_section_summary_hidden", _mt.MT_TPL_TRANSPORT_025, p0=len(hidden))
    elif has_tools:
        summary = _errors.make_message("outbound_section_summary_tools", _mt.MT_OUTBOUND_PREVIEW_UI_005)
    else:
        summary = ""
    if details:
        sections.append((True, (summary, "\n\n".join(details))))
    return sections


def authorize_outbound(url, model, preview, key="", exact_body=None, *, turn_context=None, approver=None):
    # Exact bytes and destination still require a fresh decision for every request.
    if url not in (URL, SEARCH_URL, "https://api.deepseek.com/files"):
        raise _errors.make_error(AttachmentError, "transport_authorize_outbound_l170", _sv.SV_OUTBOUND_ERROR_MULTI_SINK_003)
    active_approver = approver if approver is not None else (turn_context.approver if turn_context is not None else None)
    if active_approver is None:
        raise _errors.make_error(AttachmentError, "transport_authorize_outbound_l173", _sv.SV_OUTBOUND_ERROR_MULTI_SINK_004)
    descriptor = outbound_descriptor(url, model, preview, key, exact_body)
    if url == URL and turn_context is not None and turn_context.execution is not None:
        descriptor["guidance_state"] = turn_context.execution.state
    if active_approver.approve_outbound(descriptor) is not True:
        raise _errors.make_error(AttachmentError, "transport_authorize_outbound_l178", _sv.SV_OUTBOUND_ERROR_MULTI_SINK_004)


def prepare_guidance_request(payload, key, turn_context):
    connection = turn_context.connection
    execution = turn_context.execution
    report_state = turn_context.report_state
    notify_integrity = turn_context.notify_integrity
    context_carrier = payload["messages"][1]
    content = context_carrier["content"]
    context = json.loads(content[0]["text"] if isinstance(content, list) else content)
    context.pop(_pz.PZ_MODEL_CONTEXT_PROTOCOL_026, None)
    context.pop(_pz.PZ_MODEL_CONTEXT_PROTOCOL_042, None)
    report = guidance.integrity(config.DATABASE.parent, config.VERSION, execution.check_snapshots)
    if report != report_state.get("sent"):
        context[_pz.PZ_MODEL_CONTEXT_PROTOCOL_026] = redact_data(guidance.summary(report), key)
    if report != execution.last_report:
        if notify_integrity is not None:
            notify_integrity(tuple(row["file"] for row in report[0] if row["status"] == _sv.SV_GUIDANCE_INTEGRITY_STATUS_001))
        guidance.event(connection, execution.round_id, _pz.PZ_MODEL_CONTEXT_PROTOCOL_040, json.dumps(
            context.get(_pz.PZ_MODEL_CONTEXT_PROTOCOL_026, redact_data(guidance.summary(report), key)), ensure_ascii=False))
        execution.last_report = report
    loaded = []
    for snapshot in execution.snapshots:
        original, _ = guidance.parse_guidance(snapshot.raw)
        text = redact_secrets(original, key)
        # A100: the agent can check the text it received; same value as the program record.
        loaded.append({_sv.SV_FLOW_GUIDANCE_EVIDENCE_001: snapshot.name, _sv.SV_GUIDANCE_EVIDENCE_SCHEMA_011: snapshot.version,
                       _sv.SV_GUIDANCE_EVIDENCE_SCHEMA_003: guidance.digest(text.encode()), _sv.SV_FLOW_GUIDANCE_EVIDENCE_002: text})
    if loaded:
        context[_pz.PZ_MODEL_CONTEXT_PROTOCOL_042] = loaded
    text = json.dumps(context, ensure_ascii=False)
    if isinstance(content, list):
        context_carrier["content"] = [{**content[0], "text": text}, *content[1:]]
    else:
        context_carrier["content"] = text
    return report


def file_approval_ids(connection, turn_id, tool_ids=(), decision=None):
    if not tool_ids and decision is None:
        return ()
    rows = connection.execute(_sv.SV_SQL_DDL_034, (turn_id,))
    approvals, needed = {}, set()
    if decision is not None:
        needed.add(decision)
    for number, phase, reference, request_id in rows:
        if phase == _sv.SV_FILE_SECURITY_EVENT_SCHEMA_019:
            approvals[reference] = number
        elif request_id in tool_ids:
            needed.add(reference)
    if not needed.issubset(approvals):
        raise _errors.make_error(AttachmentError, "transport_file_approval_ids_l243", _sv.SV_OUTBOUND_ERROR_MULTI_SINK_001)
    return tuple(sorted(approvals[reference] for reference in needed))


def outbound_logging_problem(connection, execution, category, detail, notify_audit=None):
    execution.records.append(_sv.SV_PROGRAM_STATUS_STORED_034 + detail)
    log_failed = False
    try:
        record_local_problem(connection, category, detail)
    except (sqlite3.Error, OSError):
        log_failed = True
    if notify_audit is not None:
        tpl = _mt.MT_OUTBOUND_AUDIT_NOTICE_UI_001 + "{detail}" + (_mt.MT_ARCHIVE_CONFLICT_UI_SUFFIX_001 if log_failed else "")
        code = "outbound_audit_notice_log_failed" if log_failed else "outbound_audit_notice"
        notify_audit(_errors.make_message(code, tpl, detail=detail))


def audited_transport(url, model, preview, key, body, request, timeout, read_response,
                      *, tool_ids=(), decision=None, on_start=None, turn_context=None, opener=None):
    request_id = uuid4().hex
    active = turn_context is not None and turn_context.execution is not None
    if active:
        connection = turn_context.connection
        execution = turn_context.execution
        turn_id = execution.round_id
        approvals = file_approval_ids(connection, turn_id, tool_ids, decision)
        endpoint = "chat" if url == URL else "search" if url == SEARCH_URL else "attachment"
    try:
        authorize_outbound(url, model, preview, key, exact_body=body, turn_context=turn_context)
    except AttachmentError:
        if active:
            try:
                audit_trail.start(connection, turn_id, request_id, endpoint, body, approvals, cancelled=True)
            except (sqlite3.Error, OSError):
                outbound_logging_problem(connection, execution, "audit_cancel_write_failed",
                                         _sv.SV_TPL_TRANSPORT_033.format(request_id=request_id),
                                         turn_context.notify_audit)
        raise
    status = "failed"
    recorded = False
    response_sha256 = None
    active_opener = opener if opener is not None else (
        turn_context.opener if turn_context is not None and turn_context.opener is not None else default_opener
    )
    _mark_outbound_active(request_id)
    try:
        if active:
            audit_trail.start(connection, turn_id, request_id, endpoint, body, approvals, approved=url != URL)
            recorded = True
        if on_start is not None:
            on_start()
        with active_opener(request, timeout=timeout) as response:
            # Review fixes (v35.5 r2, r3): every endpoint stops reading at a fixed upper limit.
            raw = response.read(RESPONSE_BYTE_LIMIT + 1)
        if len(raw) > RESPONSE_BYTE_LIMIT:
            raise _errors.make_error(ResponseTooLarge, "transport_audited_transport_l295", _sv.SV_TPL_TRANSPORT_034, p1=RESPONSE_BYTE_LIMIT // 1024**2)
        if active and endpoint == "chat":
            # A102: hash the exact bytes received before parsing them.
            response_sha256 = hashlib.sha256(raw).hexdigest()
        value = read_response(io.BytesIO(raw))
        status = "replied"
        if response_sha256 is not None:
            execution.last_reply = (request_id, response_sha256)
        return value
    except (TimeoutError, URLError) as error:
        if isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError):
            status = "timed_out"
        raise
    finally:
        try:
            if recorded:
                try:
                    audit_trail.finish(connection, turn_id, request_id, status, response_sha256)
                except (sqlite3.Error, OSError):
                    outbound_logging_problem(connection, execution, "audit_finalisation_failed",
                                             _sv.SV_TPL_TRANSPORT_035.format(request_id=request_id),
                                             turn_context.notify_audit)
        finally:
            _clear_outbound_active(request_id)


def request_api(url, payload, key, *, turn_context=None, opener=None):
    # Freeze bytes before approval; a changed endpoint/payload needs a new dialog.
    verification = turn_context if (url == URL and turn_context is not None and turn_context.execution is not None) else None
    report = prepare_guidance_request(payload, key, verification) if verification is not None else None
    body = json.dumps(payload, ensure_ascii=True).encode("ascii")
    if verification is not None:
        connection = verification.connection
        execution = verification.execution
        report_state = verification.report_state
        actual = json.loads(body)["messages"][1]["content"]
        actual = json.loads(actual[0]["text"] if isinstance(actual, list) else actual)
        sent = actual.get(_pz.PZ_MODEL_CONTEXT_PROTOCOL_042, [])
        evidence = [{_sv.SV_FLOW_GUIDANCE_EVIDENCE_001: snap.name, _sv.SV_GUIDANCE_EVIDENCE_SCHEMA_011: snap.version, _sv.SV_GUIDANCE_EVIDENCE_SCHEMA_005: snap.sha256,
                     _sv.SV_GUIDANCE_EVIDENCE_SCHEMA_001: guidance.digest(guidance.parse_guidance(snap.raw)[0].encode()),
                     _sv.SV_GUIDANCE_EVIDENCE_SCHEMA_003: guidance.digest(item[_sv.SV_FLOW_GUIDANCE_EVIDENCE_002].encode())}
                    for snap, item in zip(execution.snapshots, sent, strict=True)]
        detail = json.dumps({_sv.SV_GUIDANCE_EVIDENCE_SCHEMA_007: execution.state, _sv.SV_GUIDANCE_EVIDENCE_SCHEMA_010: evidence,
                             _sv.SV_GUIDANCE_EVIDENCE_SCHEMA_006: guidance.digest(body)}, ensure_ascii=False)
    outcome = _sv.SV_GUIDANCE_EVIDENCE_SCHEMA_008
    try:
        def attempted():
            nonlocal outcome
            outcome = _sv.SV_OUTBOUND_RECORD_003

        request = Request(url, data=body,
                          headers={"Content-Type": "application/json; charset=utf-8",
                                   "Authorization": f"Bearer {key}"})
        tool_ids = {message.get("tool_call_id") for message in payload.get("messages", [])
                    if isinstance(message, dict) and message.get("role") == "tool"
                    and message.get("tool_call_id")}
        response_data = audited_transport(url, payload.get("model", "public-search"),
                                          body.decode("ascii"), key, body, request, 115, json.load,
                                          tool_ids=tool_ids, on_start=attempted, turn_context=turn_context, opener=opener)
        outcome = _sv.SV_GUIDANCE_EVIDENCE_SCHEMA_012
        if verification is not None:
            report_state["sent"] = report
        return response_data
    finally:
        if verification is not None:
            try:
                guidance.event(connection, execution.round_id, outcome, detail)
            except (sqlite3.Error, OSError):
                outbound_logging_problem(connection, execution, "guidance_event_write_failed",
                                         _sv.SV_TPL_TRANSPORT_036.format(p1=execution.round_id),
                                         verification.notify_audit)
            execution.records.append(_sv.SV_TPL_TRANSPORT_037.format(outcome=outcome, detail=detail))


def api_error_message(error, key):
    with error:
        try:
            raw = error.read(16384).decode("utf-8", errors="replace").strip()
        except OSError:
            return ""
    try:
        message = json.loads(raw)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        message = "" if raw.startswith("<") else raw
    if not isinstance(message, str):
        return ""
    redacted = message.replace(key, _sv.SV_OUTBOUND_RECORD_002)
    return "".join(char if char.isprintable() else " " for char in redacted)[:600]
