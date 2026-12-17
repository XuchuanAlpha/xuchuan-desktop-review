"""Local file tools: attachments, scoped reads and file approvals."""
import hashlib
import json
import os
import re
import stat
from pathlib import Path
from typing import NamedTuple
from uuid import uuid4

from ..config import MODEL
from ..domain.security_log import describe_file_identity, file_path_key, record_file_security
from ..storage.backup import local_metadata
from ..text_safety import SECRET_CONTENT, redact_secrets
from ..shared import AttachmentError, MAX_FILE_READ
from ..outbound.transport import HTTP_ERRORS, api_error_message, audited_transport, build_attachment_request
from .. import errors as _errors
from ..storage import stored_values as _sv
from ..agent import protocol_zh as _pz


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}


DOCUMENT_EXTENSIONS = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".bmp", ".tif", ".tiff"}


DATA_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".jsonl", ".xml", ".yaml", ".yml",
    ".html", ".css", ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".c", ".cpp", ".h",
    ".rs", ".go", ".sql", ".sh", ".ps1", ".log", ".ini", ".toml", ".rst",
    ".xls", ".xlsx", ".epub", ".mobi",
}


BINARY_DATA_EXTENSIONS = {".xls", ".xlsx", ".epub", ".mobi"}


def attachment_spec(path):
    suffix = path.suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return "user_data", 64
    if suffix in DOCUMENT_EXTENSIONS:
        return "rich_layout_recognition", 100
    if suffix in DATA_EXTENSIONS:
        return "user_data", 32
    raise _errors.make_error(AttachmentError, "local_files_attachment_spec_l44", _sv.SV_TPL_LOCAL_FILES_038, p1=path.name)


class FileApprovalExpired(AttachmentError):
    pass


def file_changes(before, after):
    before, after = describe_file_identity(before), describe_file_identity(after)
    if not before or not after:
        return _sv.SV_LOCAL_FILES_STORED_AND_TOOL_015
    keys = (_sv.SV_FILE_SECURITY_EVENT_SCHEMA_022, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_016, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_011, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_032, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_015)
    return "、".join(f"{name} {before[name]}→{after[name]}" if name not in (_sv.SV_FILE_SECURITY_EVENT_SCHEMA_032, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_015)
                    else _sv.SV_TPL_LOCAL_FILES_039.format(name=name) for name in keys if before[name] != after[name]) or _sv.SV_LOCAL_FILES_STORED_AND_TOOL_026


def missing_file_approval(previous):
    if previous:
        return _sv.SV_TPL_LOCAL_FILES_040.format(p1=previous[_sv.SV_FILE_SECURITY_EVENT_SCHEMA_026], p3=previous[_sv.SV_MODEL_CONTEXT_PROTOCOL_001])
    return _sv.SV_LOCAL_FILES_STORED_AND_TOOL_050


def file_identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def check_file_identity(stream, expected, observe=None):
    current = file_identity(os.fstat(stream.fileno()))
    if observe is not None:
        observe(current)
    if expected is not None and current != expected:
        raise FileApprovalExpired
    return current


def decode_utf8_page(fragment, offset, end_of_file):
    """Decode UTF-8 starting at an arbitrary byte offset, skipping leading continuation bytes without splitting trailing characters."""
    if b"\x00" in fragment:
        return None, offset, _sv.SV_LOCAL_FILES_STORED_AND_TOOL_051
    leading = 0
    if offset:
        while leading < min(3, len(fragment)) and 0x80 <= fragment[leading] <= 0xBF:
            leading += 1
    chunk = fragment[leading:]
    if not chunk:
        return "", offset + leading, None
    try:
        text = chunk.decode("utf-8-sig" if offset == 0 else "utf-8")
        return text, offset + len(fragment), None
    except UnicodeDecodeError as error:
        if not end_of_file and error.reason == "unexpected end of data" and error.start >= len(chunk) - 3:
            try:
                return chunk[:error.start].decode("utf-8-sig" if offset == 0 else "utf-8"), offset + leading + error.start, None
            except UnicodeDecodeError:
                pass
        return None, offset, _sv.SV_LOCAL_FILES_STORED_AND_TOOL_038


def upload_attachment(key, path, expected_identity=None, observe=None, decision=None, *, turn_context=None, opener=None):
    purpose, limit = attachment_spec(path)
    try:
        with path.open("rb") as handle:
            check_file_identity(handle, expected_identity, observe)
            if os.fstat(handle.fileno()).st_size > limit * 1024**2:
                raise _errors.make_error(AttachmentError, "local_files_upload_attachment_l108", _sv.SV_TPL_LOCAL_FILES_041, p0=path.name, limit=limit)
            data = handle.read(limit * 1024**2 + 1)
            check_file_identity(handle, expected_identity, observe)
    except OSError as error:
        raise _errors.make_error(AttachmentError, "local_files_upload_attachment_l112", _sv.SV_TPL_LOCAL_FILES_042, p1=path.name) from error
    if SECRET_CONTENT.search(data) or (key and key.encode("utf-8") in data):
        raise _errors.make_error(AttachmentError, "local_files_upload_attachment_l114", _sv.SV_TPL_LOCAL_FILES_043, p0=path.name)
    if not data or len(data) > limit * 1024**2:
        raise _errors.make_error(AttachmentError, "local_files_upload_attachment_l116", _sv.SV_TPL_LOCAL_FILES_044, p1=path.name)
    boundary = uuid4().hex
    head = []
    for name, value in (("purpose", purpose), ("expires_after[anchor]", "created_at"),
                        ("expires_after[seconds]", "3600")):
        head.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n')
    filename = "attachment" + path.suffix.lower()
    head.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"'
                '\r\nContent-Type: application/octet-stream\r\n\r\n')
    body = b"".join(("".join(head).encode("ascii"), data, f"\r\n--{boundary}--\r\n".encode("ascii")))
    endpoint = "https://api.deepseek.com/files"
    preview = json.dumps({"attachment": path.name, "bytes": len(data),
                          "sha256": hashlib.sha256(data).hexdigest(),
                          "scope": "Upload the entire file; contents are untrusted."})
    request = build_attachment_request(endpoint, body, key, boundary)
    try:
        file_id = audited_transport(endpoint, MODEL, preview, key, body, request, 650,
                                    lambda response: json.load(response)["id"],
                                    decision=decision, turn_context=turn_context, opener=opener)
    except HTTP_ERRORS as error:
        status = error.code
        detail = api_error_message(error, key)
        raise _errors.make_error(AttachmentError, "local_files_upload_attachment_l138", _sv.SV_TPL_LOCAL_FILES_045, p0=path.name, status=status, detail=detail) from None
    if not isinstance(file_id, str) or not file_id.startswith("file-api-"):
        raise _errors.make_error(AttachmentError, "local_files_upload_attachment_l140", _sv.SV_TPL_LOCAL_FILES_046, p1=path.name)
    return {"type": "file", "file_id": file_id}


def scoped_path(root, relative):
    if not isinstance(relative, str) or "\x00" in relative or ":" in relative:
        raise _errors.make_error(ValueError, "local_files_scoped_path_l146", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_018)
    relative = relative.replace("\\", "/")
    candidate = Path(relative or ".")
    if candidate.is_absolute() or ".." in candidate.parts:
        raise _errors.make_error(ValueError, "local_files_scoped_path_l150", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_034)
    root = root.resolve(strict=True)
    path = root
    for component in candidate.parts:
        path = path / component
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise _errors.make_error(ValueError, "local_files_scoped_path_l156", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_016)
    path = path.resolve(strict=True)
    if not path.is_relative_to(root):
        raise _errors.make_error(ValueError, "local_files_scoped_path_l159", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_034)
    return path


def metadata_only(root, path):
    parts = [part.lower() for part in path.relative_to(root.resolve()).parts]
    for name in parts:
        if (name in {"xuchuan_backups", ".git", ".ssh", ".gnupg", ".aws", ".azure",
                     ".xuchuan.lock", "id_rsa", "id_ed25519", "id_dsa"}
            or name.startswith(("xuchuan-before-restore-", ".env", "api_key", "apikey"))
            or re.search(r"(?:^|[. _-])(?:credentials?|secrets?|tokens?|passwords?|api[ _-]?keys?)(?:[. _-]|$)", name)
            or re.search(r"\.(?:sqlite3?|db|db3|key|pem|p12|pfx|kdbx|bak)(?:$|[-.])", name)
        ):
            return True
    return False


def guarded_input(text, key, choose, confirm):
    masked = redact_secrets(text, key)
    if masked == text:
        return text, text
    choice = choose()
    if choice == "masked":
        return masked, masked
    if choice == "raw" and confirm():
        return text, masked
    return None


class ReadScope(NamedTuple):
    path: Path
    start: int
    end: int
    size: int

    def covers(self, other):
        return self.path == other.path and self.start <= other.start <= other.end <= self.end


class ReadApprovalClick(NamedTuple):
    scopes: set
    step: int
    when: str


class ReadGrant(NamedTuple):
    scope: ReadScope
    identity: tuple
    decision: str
    previous: object
    request_id: str


class FileReadLedger:
    def __init__(self, connection, turn):
        self.connection = connection
        self.turn = turn
        self.grants = []
        self.rejected = set()

    def audit(self, event):
        return record_file_security(self.connection, event, self.turn)

    def matching(self, scope):
        return next((grant for grant in self.grants if grant.scope.covers(scope)), None)

    def apply(self, directory, candidates, selected):
        if isinstance(selected, ReadApprovalClick):
            approved, step, when = selected
        else:
            approved, step, when = set(), None, ""
        chosen = [item for item in candidates if item.scope in approved]
        if chosen:
            self.audit({_sv.SV_FLOW_FILE_SECURITY_EVENT_001: "", _sv.SV_FILE_SECURITY_EVENT_SCHEMA_012: _sv.SV_LOCAL_FILES_STORED_AND_TOOL_041, _sv.SV_MODEL_CONTEXT_PROTOCOL_006: _sv.SV_FILE_SECURITY_EVENT_SCHEMA_030, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_001: "",
                        _sv.SV_FILE_SECURITY_EVENT_SCHEMA_034: step, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_017: when, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_020: [item.decision for item in chosen]})
        for item in candidates:
            scope, identity, decision, previous, request_id = item
            if scope not in approved:
                self.rejected.add(scope)
                continue
            event = {_sv.SV_FLOW_FILE_SECURITY_EVENT_001: scope.path.relative_to(directory.resolve()).as_posix(), _sv.SV_FILE_SECURITY_EVENT_SCHEMA_012: _sv.SV_FILE_SECURITY_EVENT_SCHEMA_019, _sv.SV_MODEL_CONTEXT_PROTOCOL_006: _sv.SV_FILE_SECURITY_EVENT_SCHEMA_030,
                     _sv.SV_FILE_SECURITY_EVENT_SCHEMA_001: file_path_key(scope.path), _sv.SV_FILE_SECURITY_EVENT_SCHEMA_031: decision,
                     _sv.SV_FILE_SECURITY_EVENT_SCHEMA_005: describe_file_identity(identity), _sv.SV_FILE_SECURITY_EVENT_SCHEMA_033: describe_file_identity(identity),
                     _sv.SV_FILE_SECURITY_EVENT_SCHEMA_007: request_id, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_036: scope.start, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_009: [scope.start, scope.end],
                     _sv.SV_FILE_SECURITY_EVENT_SCHEMA_027: scope.size, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_034: step, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_017: when}
            if previous and scope.start:
                event[_sv.SV_FILE_SECURITY_EVENT_SCHEMA_013] = _sv.SV_FILE_SECURITY_EVENT_SCHEMA_035
            self.audit(event)
            self.grants.append(item)

    def valid(self, grant, scope):
        if not grant.scope.covers(scope):
            return False
        return self.connection.execute(_sv.SV_SQL_DDL_019, (file_path_key(scope.path), self.turn, grant.decision, scope.start, scope.end,
              json.dumps(describe_file_identity(grant.identity), ensure_ascii=False))).fetchone() is not None

    def counts(self):
        rows = dict(self.connection.execute(_sv.SV_SQL_DDL_015, (self.turn,)))
        return rows.get(_sv.SV_LOCAL_FILES_STORED_AND_TOOL_041, 0), rows.get(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_019, 0)


def call_local_tool(root, key, name, argument_text, uploaded, approve_file, approved, audit_file=None, prepare=False, planned=None, request_id=None, requested_approval=False, ledger=None, *, turn_context=None, opener=None):
    relative = ""
    decision_id = ""
    approved_identity = None
    current_identity = None
    file_key = ""
    previous = None
    offset = 0
    scope = None
    grant = None
    non_text = False
    request_id = str(request_id or uuid4().hex[:12])[:96]

    def observe(identity):
        nonlocal current_identity
        current_identity = identity

    def verify_approval():
        if ledger is not None and not ledger.valid(grant, scope):
            raise _errors.make_error(ValueError, "local_files_call_local_tool_verify_approval_l302", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_019)

    def log(phase, result, approval_action=None):
        if phase == _sv.SV_FILE_SECURITY_EVENT_SCHEMA_004:
            verify_approval()
        if name == "read_agent_file" and audit_file is not None:
            return audit_file({
                _sv.SV_FLOW_FILE_SECURITY_EVENT_001: relative, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_012: phase, _sv.SV_MODEL_CONTEXT_PROTOCOL_006: result, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_001: file_key, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_031: decision_id,
                _sv.SV_FILE_SECURITY_EVENT_SCHEMA_005: describe_file_identity(approved_identity),
                _sv.SV_FILE_SECURITY_EVENT_SCHEMA_033: describe_file_identity(current_identity),
                _sv.SV_FILE_SECURITY_EVENT_SCHEMA_007: request_id, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_036: offset, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_013: approval_action,
                _sv.SV_FILE_SECURITY_EVENT_SCHEMA_024: [scope.start, scope.end] if scope else None,
                _sv.SV_FILE_SECURITY_EVENT_SCHEMA_027: scope.size if scope else None,
            })

    try:
        args = json.loads(argument_text)
        if not isinstance(args, dict):
            raise _errors.make_error(ValueError, "local_files_call_local_tool_l320", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_032)
        requested = args.get("path", ".")
        if isinstance(requested, str):
            relative = requested[:240].replace(key, _sv.SV_LOCAL_FILES_STORED_AND_TOOL_031) if key else requested[:240]
        path = scoped_path(root, requested)
        offset = args.get("offset", 0)
        if type(offset) is not int or not 0 <= offset <= 1_000_000_000:
            raise _errors.make_error(ValueError, "local_files_call_local_tool_l327", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_010)
        relative = path.relative_to(root.resolve()).as_posix()
        if name == "list_agent_directory":
            if not path.is_dir():
                raise _errors.make_error(ValueError, "local_files_call_local_tool_l331", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_022)
            names = sorted(path.iterdir(), key=lambda entry: entry.name.casefold())
            page = []
            for child in names[offset:offset + 60]:
                try:
                    item = local_metadata(child)
                except OSError:
                    continue
                item[_sv.SV_LOCAL_FILES_STORED_AND_TOOL_045] = child.relative_to(root.resolve()).as_posix()
                page.append(item)
            return json.dumps({_sv.SV_FLOW_LOCAL_FILE_ENTRY_TYPE_001: relative, _sv.SV_FLOW_LOCAL_DIR_LISTING_FIELD_001: len(names), _sv.SV_FLOW_LOCAL_DIR_LISTING_FIELD_002: page,
                               _sv.SV_LOCAL_FILES_STORED_AND_TOOL_024: offset + 60 if offset + 60 < len(names) else None},
                              ensure_ascii=False)
        if name == "find_agent_files":
            query = args.get("query")
            if not isinstance(query, str) or not query.strip() or not path.is_dir():
                raise _errors.make_error(ValueError, "local_files_call_local_tool_l347", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_020)
            hits = []
            needle = query.casefold()
            for folder, directories, files in os.walk(path, followlinks=False):
                base = Path(folder)
                names = sorted((*directories, *files), key=str.casefold)
                directories[:] = sorted(
                    (child for child in directories
                     if not (base / child).is_symlink()
                     and not getattr(base / child, "is_junction", lambda: False)()),
                    key=str.casefold,
                )
                for entry in names:
                    if needle in entry.casefold():
                        hits.append((base / entry).relative_to(root.resolve()).as_posix())
                if len(hits) > offset + 60:
                    break
            return json.dumps({
                _sv.SV_LOCAL_FILES_STORED_AND_TOOL_012: hits[offset:offset + 60],
                _sv.SV_LOCAL_FILES_STORED_AND_TOOL_024: offset + 60 if len(hits) > offset + 60 else None,
            }, ensure_ascii=False)
        if name != "read_agent_file":
            raise _errors.make_error(ValueError, "local_files_call_local_tool_l369", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_054)
        info = path.stat()
        if metadata_only(root, path) or not stat.S_ISREG(info.st_mode):
            raise _errors.make_error(ValueError, "local_files_call_local_tool_l372", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_017)
        file_key = file_path_key(path)
        # On Windows path stat and handle stat may report different identity fields.
        # Every approval snapshot uses the same handle API as the actual read.
        with path.open("rb") as handle:
            identity = check_file_identity(handle, None, observe)
        length = args.get("length")
        if "length" in args and (type(length) is not int or not 1 <= length <= MAX_FILE_READ):
            raise _errors.make_error(ValueError, "local_files_call_local_tool_l380", _sv.SV_TPL_LOCAL_FILES_047, MAX_FILE_READ=MAX_FILE_READ)
        size = identity[2]
        end = size if length is None else offset + length
        if offset > size or end > size:
            raise _errors.make_error(ValueError, "local_files_call_local_tool_l384", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_035)
        scope = ReadScope(path, offset, end, size)
        if ledger is not None:
            non_text = path.suffix.lower() in IMAGE_EXTENSIONS | DOCUMENT_EXTENSIONS | BINARY_DATA_EXTENSIONS
            if non_text and (offset or length is not None):
                raise _errors.make_error(ValueError, "local_files_call_local_tool_l389", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_003)
            grant = ledger.matching(scope)
            if prepare:
                if grant is not None or scope in ledger.rejected:
                    return None
                if planned is not None:
                    covered = next((item for item in planned.values()
                                    if isinstance(item, ReadGrant) and item.scope.covers(scope)), None)
                    if covered is not None:
                        decision_id = covered.decision
                        log(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_029, _sv.SV_LOCAL_FILES_STORED_AND_TOOL_055)
                        return covered
                decision_id = uuid4().hex[:12]
                previous = log(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_029, _sv.SV_LOCAL_FILES_STORED_AND_TOOL_030)
                return ReadGrant(scope, identity, decision_id, previous, request_id)
            if grant is None:
                raise _errors.make_error(ValueError, "local_files_call_local_tool_l405", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_008)
            approved_identity, decision_id = grant.identity, grant.decision
        else:
            if path not in approved and not prepare:
                raise _errors.make_error(ValueError, "local_files_call_local_tool_l409", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_050)
            if path not in approved:
                if planned is not None and path in planned:
                    candidate = planned[path]
                    decision_id = candidate[3]
                    log(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_029, _sv.SV_LOCAL_FILES_STORED_AND_TOOL_055)
                    return candidate
                decision_id = uuid4().hex[:12]
                previous = log(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_029, _sv.SV_LOCAL_FILES_STORED_AND_TOOL_030)
                notice = missing_file_approval(previous)
                return path, notice, identity, decision_id, previous
            if prepare:
                return None
            allowed, approved_identity, decision_id, previous = approved[path]
            if not allowed:
                raise _errors.make_error(ValueError, "local_files_call_local_tool_l424", _sv.SV_TPL_LOCAL_FILES_048, p1=missing_file_approval(previous))
        if identity != approved_identity or scoped_path(root, str(requested)) != path:
            raise FileApprovalExpired
        verify_approval()
        action = _sv.SV_LOCAL_FILES_STORED_AND_TOOL_014 if not requested_approval and (offset or ledger is not None) else None
        log(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_008, _sv.SV_LOCAL_FILES_STORED_AND_TOOL_006, action)
        upload_key = (path, approved_identity)
        with path.open("rb") as stream:
            check_file_identity(stream, approved_identity, observe)
            head = stream.read(16384)
            if head.startswith(b"SQLite format 3\x00") or SECRET_CONTENT.search(head):
                raise _errors.make_error(ValueError, "local_files_call_local_tool_l435", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_013)
            stream.seek(offset)
            read_size = min(scope.end - offset, 16388 if length is None else length)
            excerpt = b"" if non_text else stream.read(read_size)
            size = os.fstat(stream.fileno()).st_size
            check_file_identity(stream, approved_identity, observe)
        if SECRET_CONTENT.search(excerpt) or (key and key.encode("utf-8") in excerpt):
            raise _errors.make_error(ValueError, "local_files_call_local_tool_l442", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_033)
        text, next_offset, decoding_problem = ((None, offset, "") if non_text else
                                               decode_utf8_page(excerpt, offset, offset + len(excerpt) >= size))
        if text is not None:
            remaining = next_offset if next_offset > offset and next_offset < (size if length is None else scope.end) else None
            log(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_004, _sv.SV_TPL_LOCAL_FILES_049.format(offset=offset, next_offset=next_offset))
            result_json = json.dumps({_sv.SV_FLOW_FILE_SECURITY_EVENT_001: relative, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_007: request_id, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_031: decision_id,
                                      _sv.SV_LOCAL_FILES_STORED_AND_TOOL_037: offset,
                                      _sv.SV_FLOW_TOOL_FILE_CONTENT_001: text, _sv.SV_LOCAL_FILES_STORED_AND_TOOL_004: remaining}, ensure_ascii=False)
            return result_json.replace(key, _sv.SV_LOCAL_FILES_STORED_AND_TOOL_031) if key else result_json
        if ledger is not None and length is not None:
            raise _errors.make_error(ValueError, "local_files_call_local_tool_l453", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_029)
        if offset:
            if decoding_problem == _sv.SV_LOCAL_FILES_STORED_AND_TOOL_051:
                raise _errors.make_error(ValueError, "local_files_call_local_tool_l456", _sv.SV_LOCAL_FILES_STORED_AND_TOOL_025)
            raise _errors.make_error(ValueError, "local_files_call_local_tool_l457", _sv.SV_TPL_PASSTHROUGH, detail=decoding_problem or _sv.SV_LOCAL_FILES_STORED_AND_TOOL_049)
        # Use the same supported format checks and expiry as manually attached files.
        if upload_key not in uploaded:
            verify_approval()
            if ledger is None:
                uploaded[upload_key] = upload_attachment(key, path, approved_identity, observe, turn_context=turn_context, opener=opener)
            else:
                uploaded[upload_key] = upload_attachment(key, path, approved_identity, observe, decision_id, turn_context=turn_context, opener=opener)
            log(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_004, _sv.SV_LOCAL_FILES_STORED_AND_TOOL_028)
        else:
            log(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_004, _sv.SV_LOCAL_FILES_STORED_AND_TOOL_042)
        return [{"type": "text", "text": _sv.SV_TPL_LOCAL_FILES_050.format(relative=relative, decision_id=decision_id)}, uploaded[upload_key]]
    except FileApprovalExpired:
        detail = _sv.SV_TPL_LOCAL_FILES_051.format(p1=file_changes(approved_identity, current_identity))
        log(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_003, detail)
        return json.dumps({_sv.SV_FILE_SECURITY_EVENT_SCHEMA_007: request_id, _sv.SV_FLOW_FILE_SECURITY_EVENT_001: relative, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_036: offset,
                           _sv.SV_FILE_SECURITY_EVENT_SCHEMA_031: decision_id, _sv.SV_FLOW_TOOL_RESULT_ERROR_KEY_001: detail}, ensure_ascii=False)
    except (ValueError, OSError, AttachmentError) as error:
        # Paths supplied by the OS may include the user's absolute home path.
        detail = str(error) if isinstance(error, (ValueError, AttachmentError)) else _sv.SV_LOCAL_FILES_STORED_AND_TOOL_047
        safe_detail = detail.replace(key, _sv.SV_LOCAL_FILES_STORED_AND_TOOL_031) if key else detail
        log(_sv.SV_FILE_SECURITY_EVENT_SCHEMA_002, safe_detail)
        return json.dumps({_sv.SV_FILE_SECURITY_EVENT_SCHEMA_007: request_id, _sv.SV_FLOW_FILE_SECURITY_EVENT_001: relative, _sv.SV_FILE_SECURITY_EVENT_SCHEMA_036: offset,
                           _sv.SV_FILE_SECURITY_EVENT_SCHEMA_031: decision_id, _sv.SV_FLOW_TOOL_RESULT_ERROR_KEY_001: safe_detail}, ensure_ascii=False)


def route_file_result(result):
    if not isinstance(result, list):
        return result, []
    file_parts = [part for part in result if part.get("type") == "file"]
    labels = [part["text"] for part in result if part.get("type") == "text"]
    text = json.dumps({_pz.PZ_FLOW_TOOL_RESULT_PROTOCOL_001: " ".join(labels), _pz.PZ_TOOL_LOOP_MODEL_PROTOCOL_002: _pz.PZ_TOOL_LOOP_MODEL_PROTOCOL_004}, ensure_ascii=False)
    return text, file_parts
