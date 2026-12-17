"""Requirements submission identifiers."""
from collections import Counter
import json
import os
from pathlib import Path
import re
import tempfile

from ..config import MEMORY_LIMIT, NOTE_LIMIT, VERSION
from ..limits import ARCHIVE_LIMITS, LIMITS
from .security_log import delivery_marker
from ..storage import stored_values as _sv
from .. import message_templates_zh as _mt

REQUIREMENTS_ID = re.compile(r"(v[0-9]+(?:\.[0-9]+)*[a-z]?-([1-9][0-9]{0,17}))(?=[ \t]|$)")


def requirements_identifier(content):
    first_line = content.split("\n", 1)[0].removesuffix("\r")
    match = REQUIREMENTS_ID.match(first_line)
    return match.group(1) if match else ""


REQUIREMENTS_PATTERN = re.compile(_mt.MT_SUBMISSION_FORMAT_SPEC_009, re.S)

REQUIREMENTS_WARNING_PREFIX = _mt.MT_SUBMISSION_FORMAT_SPEC_015


def requirements_submission(reply, finish_reason):
    opening, closing = _mt.MT_SUBMISSION_FORMAT_SPEC_003, _mt.MT_SUBMISSION_FORMAT_SPEC_005
    if opening not in reply and closing not in reply:
        return None, ""
    match = REQUIREMENTS_PATTERN.search(reply)
    if match and match.group(1).strip() and finish_reason in (None, "stop"):
        return match, ""
    if closing not in reply:
        reason = _sv.SV_SUBMISSION_FAILURE_REASON_038
    elif opening not in reply:
        reason = _sv.SV_SUBMISSION_FAILURE_REASON_007
    elif reply.rsplit(closing, 1)[1].strip():
        reason = _sv.SV_SUBMISSION_FAILURE_REASON_039
    elif re.search(_mt.MT_SUBMISSION_FORMAT_SPEC_002, reply) is None:
        reason = _sv.SV_SUBMISSION_FAILURE_REASON_022
    elif re.search(_mt.MT_SUBMISSION_FORMAT_SPEC_004, reply) is None:
        reason = _sv.SV_SUBMISSION_FAILURE_REASON_045
    elif match and not match.group(1).strip():
        reason = _sv.SV_SUBMISSION_FAILURE_REASON_016
    elif finish_reason not in (None, "stop"):
        reason = _sv.SV_SUBMISSION_FAILURE_REASON_041
    else:
        reason = _sv.SV_SUBMISSION_FAILURE_REASON_003
    if finish_reason == "length":
        reason += _sv.SV_SUBMISSION_FAILURE_REASON_015
    return None, reason + _sv.SV_SUBMISSION_FAILURE_REASON_018

ARCHIVE_LIMITS_KEY = "archive-byte-limits"
ARCHIVE_LIMIT_DEFAULTS = tuple(LIMITS[name].default for name in ARCHIVE_LIMITS)


def archive_byte_limits(connection):
    try:
        values = json.loads(delivery_marker(connection, ARCHIVE_LIMITS_KEY, "null"))
    except (TypeError, ValueError):
        return ARCHIVE_LIMIT_DEFAULTS
    if valid_archive_limits(values):
        return tuple(values)
    return ARCHIVE_LIMIT_DEFAULTS


def valid_archive_limits(values):
    return (isinstance(values, (tuple, list)) and len(values) == 2
            and all(type(value) is int and value >= LIMITS[name].minimum
                    for name, value in zip(ARCHIVE_LIMITS, values)))


def archive_size_problem(kind, content, limit):
    actual = len(content.encode("utf-8"))
    return _sv.SV_TPL_SUBMISSIONS_019.format(kind=kind, actual=actual, limit=limit) if actual > limit else ""


def appendix_content_problem(content, limit):
    problem = archive_size_problem(_sv.SV_OUTPUT_DELIVERY_RECORD_004, content, limit)
    if problem:
        return problem
    first = content.split("\n", 1)[0].removesuffix("\r")
    identifier = requirements_identifier(first)
    if not identifier or first != f"{identifier} Appendix":
        return _sv.SV_SUBMISSION_FAILURE_REASON_031
    if not content.partition("\n")[2].strip():
        return _sv.SV_SUBMISSION_FAILURE_REASON_048
    return ""


def appendix_format_problem(connection, content):
    problem = appendix_content_problem(content, archive_byte_limits(connection)[1])
    if problem:
        return problem
    identifier = requirements_identifier(content)
    rows = connection.execute(
        "SELECT content, status FROM requirement_request WHERE content LIKE ?", (identifier + "%",)
    )
    decisions = {status for text, status in rows if requirements_identifier(text) == identifier}
    if _sv.SV_APPROVAL_STATUS_002 not in decisions:
        if _sv.SV_MEMORY_REQUEST_STORED_014 in decisions:
            return _sv.SV_TPL_SUBMISSIONS_020.format(identifier=identifier)
        return _sv.SV_TPL_SUBMISSIONS_021.format(identifier=identifier)
    return ""


ITEM_HEADING = re.compile(r"## ([A-Za-z][A-Za-z0-9.-]*) \[P[1-3]\]")
ITEM_FIELDS = (_mt.MT_SUBMISSION_FORMAT_SPEC_006, _mt.MT_SUBMISSION_FORMAT_SPEC_016, _mt.MT_SUBMISSION_FORMAT_SPEC_007)
BLOCK_KINDS = (_mt.MT_SUBMISSION_FORMAT_SPEC_001, _mt.MT_SUBMISSION_FORMAT_SPEC_012, _mt.MT_SUBMISSION_FORMAT_SPEC_010, _mt.MT_SUBMISSION_FORMAT_SPEC_013)
BLOCK_LABELS = dict(zip(BLOCK_KINDS, (_sv.SV_DELIVERY_KIND_LABEL_002, _sv.SV_DELIVERY_KIND_LABEL_003, _sv.SV_DELIVERY_KIND_LABEL_001, _sv.SV_OUTPUT_DELIVERY_RECORD_004)))
# A103: the only combination rule. Each block kind may appear at most this many times in one
# reply, in any order; a new block kind needs only a new row here.
BLOCK_LIMITS = {_mt.MT_SUBMISSION_FORMAT_SPEC_010: 1, _mt.MT_SUBMISSION_FORMAT_SPEC_013: 1, _mt.MT_SUBMISSION_FORMAT_SPEC_012: 1, _mt.MT_SUBMISSION_FORMAT_SPEC_001: 1}
# Review fix (v35.5 r2): state that an appendix needs a list approved in an earlier turn.
OUTPUT_COMBINATIONS = (_mt.MT_SUBMISSION_FORMAT_SPEC_008)
BLOCK_TAG = re.compile(_mt.MT_SUBMISSION_FORMAT_SPEC_014)
FENCE_LINE = re.compile(r"(?m)^[ \t]*((?:`{3,}|~{3,}))(.*?)$")


def requirements_format_problem(content, limit=ARCHIVE_LIMIT_DEFAULTS[0]):
    problem = archive_size_problem(_sv.SV_DELIVERY_KIND_LABEL_001, content, limit)
    if problem:
        return problem
    lines = [line.strip() for line in content.splitlines()[1:] if line.strip()]
    if not lines:
        return _sv.SV_SUBMISSION_FAILURE_REASON_026
    seen = set()
    item, field = None, 0
    for line in lines:
        heading = ITEM_HEADING.fullmatch(line)
        if heading:
            if item and field < len(ITEM_FIELDS):
                return _sv.SV_TPL_SUBMISSIONS_022.format(item=item, p3=ITEM_FIELDS[field])
            item = heading[1]
            if item in seen:
                return _sv.SV_TPL_SUBMISSIONS_023.format(item=item)
            seen.add(item)
            field = 0
            continue
        name, sep, value = line.partition("：")
        if name not in ITEM_FIELDS or not sep:
            return _sv.SV_SUBMISSION_FAILURE_REASON_005
        if not item or field >= len(ITEM_FIELDS):
            return _sv.SV_SUBMISSION_FAILURE_REASON_028
        if name != ITEM_FIELDS[field] or not value.strip():
            return _sv.SV_TPL_SUBMISSIONS_024.format(item=item, p3=ITEM_FIELDS[field])
        field += 1
    if not item or field < len(ITEM_FIELDS):
        return _sv.SV_TPL_SUBMISSIONS_025.format(p1=ITEM_FIELDS[field]) if item else _sv.SV_SUBMISSION_FAILURE_REASON_046
    return ""


def reply_block_spans(reply):
    """Yield top-level spans. A nested group is ambiguous as a whole."""
    stack = []
    kinds = []
    ambiguous = False
    fence = None
    fences = iter(FENCE_LINE.finditer(reply))
    next_fence = next(fences, None)
    for token in BLOCK_TAG.finditer(reply):
        while next_fence is not None and next_fence.start() < token.start():
            delimiter = next_fence[1]
            if fence is None:
                fence = delimiter
            elif delimiter.startswith(fence) and not next_fence[2].strip():
                fence = None
            next_fence = next(fences, None)
        if fence is not None:
            continue
        closing, kind, _ = token.groups()
        if not token[0].endswith(">"):
            if not stack and not closing and not reply[reply.rfind("\n", 0, token.start()) + 1:token.start()].strip():
                yield token, None, token.end(), [kind], _sv.SV_SUBMISSION_FAILURE_REASON_030
            continue
        line_prefix = reply[reply.rfind("\n", 0, token.start()) + 1:token.start()]
        if not closing and line_prefix.strip():
            continue
        if not stack:
            if closing:
                if not line_prefix.strip():
                    yield token, None, token.end(), [kind], _sv.SV_SUBMISSION_FAILURE_REASON_013
                continue
            stack.append(token)
            kinds = [kind]
            ambiguous = False
            continue
        if not closing:
            ambiguous = True
            kinds.append(kind)
            stack.append(token)
            continue
        if kind != stack[-1][2]:
            if not line_prefix.strip():
                ambiguous = True
                if kind not in kinds:
                    kinds.append(kind)
            continue
        start = stack.pop()
        if not stack:
            problem = _sv.SV_SUBMISSION_FAILURE_REASON_017 if ambiguous else ""
            yield start, token, token.end(), kinds, problem
    if stack:
        root = stack[0]
        yield root, None, len(reply), kinds, _sv.SV_SUBMISSION_FAILURE_REASON_017 if ambiguous else _sv.SV_SUBMISSION_FAILURE_REASON_020


def parse_reply_outputs(reply, finish_reason, spans=None):
    """Split a reply into prose, accepted blocks and failures.

    A103: (1) a block with its own format problem fails with that reason and does not count
    toward the combination; (2) the remaining blocks are taken in order, and a block that would
    exceed BLOCK_LIMITS fails with a combination-violation reason and its position; (3) a nested or ambiguous span
    fails as a whole for every kind it touches, because the violating block cannot be identified.
    """
    if spans is None:
        spans = list(reply_block_spans(reply))
    prose, accepted, failures = [], [], []
    position = 0
    used = Counter()
    for index, (start, end, stop, affected, problem) in enumerate(spans):
        prose.append(reply[position:start.start()])
        position = stop
        kind = start[2]
        label = BLOCK_LABELS[kind]
        block = reply[start.start():stop]
        item = None
        suffix = reply[stop:spans[index + 1][0].start()] if index + 1 < len(spans) else reply[stop:]
        if not problem and suffix.strip():
            problem = _sv.SV_SUBMISSION_FAILURE_REASON_049
        if not problem and kind in (_mt.MT_SUBMISSION_FORMAT_SPEC_010, _mt.MT_SUBMISSION_FORMAT_SPEC_013):
            if kind == _mt.MT_SUBMISSION_FORMAT_SPEC_010:
                prefix = reply[:start.start()]
                whitespace = prefix[prefix.rfind("\n") + 1:]
                match, problem = requirements_submission(whitespace + block, finish_reason)
                if match:
                    item = (label, match.group(1), block)
            else:
                data = reply[start.end():end.start()]
                if start[3] or end[3] or not data.startswith("\n") or not data.endswith("\n"):
                    problem = _sv.SV_SUBMISSION_FAILURE_REASON_037
                elif not data.strip():
                    problem = _sv.SV_SUBMISSION_FAILURE_REASON_014
                elif finish_reason not in (None, "stop"):
                    problem = _sv.SV_SUBMISSION_FAILURE_REASON_044
                else:
                    item = (label, data[1:-1], block)
        elif not problem:
            data = reply[start.end():end.start()]
            if finish_reason not in (None, "stop"):
                problem = _sv.SV_SUBMISSION_FAILURE_REASON_043 if finish_reason == "length" else _sv.SV_SUBMISSION_FAILURE_REASON_044
            elif kind == _mt.MT_SUBMISSION_FORMAT_SPEC_012:
                if start[3] or end[3] or "\n" in data or "\r" in data:
                    problem = _sv.SV_SUBMISSION_FAILURE_REASON_004
                elif not data.strip():
                    problem = _sv.SV_SUBMISSION_FAILURE_REASON_012
                elif len(data.strip()) > NOTE_LIMIT:
                    problem = _sv.SV_SUBMISSION_FAILURE_REASON_042
                else:
                    item = (label, data.strip(), block)
            elif len(data) > MEMORY_LIMIT or "\n" in data or "\r" in data:
                problem = _sv.SV_SUBMISSION_FAILURE_REASON_036
            else:
                try:
                    value = json.loads(data)
                except ValueError:
                    value = None
                if isinstance(value, dict) and value:
                    item = (label, value, block)
                else:
                    problem = _sv.SV_SUBMISSION_FAILURE_REASON_008
        if not problem and item is not None:
            used[kind] += 1
            if used[kind] > BLOCK_LIMITS[kind]:
                problem = (_sv.SV_TPL_SUBMISSIONS_026.format(p1=index + 1, label=label, p5=BLOCK_LIMITS[kind], OUTPUT_COMBINATIONS=OUTPUT_COMBINATIONS))
            else:
                accepted.append(item)
        if problem:
            for affected_kind in affected:
                failures.append((BLOCK_LABELS[affected_kind], problem, block))
    prose.append(reply[position:])
    return "".join(prose).strip(), accepted, failures


REQUIREMENTS_READ = {_mt.MT_SUBMISSION_FORMAT_SPEC_011, _mt.MT_SUBMISSION_FORMAT_SPEC_017}
# v35.4.1c: accept any single lowercase point-release suffix so v35.4.1c-N identifiers parse.


def next_requirements_id(connection):
    prefix = f"v{VERSION.removesuffix('.0')}-"
    highest = 0
    for (content,) in connection.execute(
            _sv.SV_SQL_DDL_039,
            (prefix + "%",)):
        identifier = requirements_identifier(content)
        if identifier.startswith(prefix):
            highest = max(highest, int(identifier[len(prefix):]))
    return f"{prefix}{highest + 1}"


def requirements_id_problem(connection, content, check_pending=False):
    expected = next_requirements_id(connection)
    identifier = requirements_identifier(content)
    if not identifier:
        return _sv.SV_TPL_SUBMISSIONS_027.format(expected=expected)
    if identifier.rsplit("-", 1)[0] != expected.rsplit("-", 1)[0]:
        return _sv.SV_TPL_SUBMISSIONS_028.format(identifier=identifier, expected=expected)
    if identifier != expected:
        return _sv.SV_TPL_SUBMISSIONS_029.format(identifier=identifier, expected=expected)
    if check_pending and any(requirements_identifier(row[0]) == identifier for row in connection.execute(
            _sv.SV_SQL_DDL_022,
            (identifier + "%",))):
        return _sv.SV_TPL_SUBMISSIONS_030.format(identifier=identifier)
    return ""


def submission_problem(connection, kind, content, *, check_format=True):
    """Single validation entry for requirements-list and appendix submissions (R10)."""
    if kind == _sv.SV_DELIVERY_KIND_LABEL_001:
        problem = requirements_id_problem(connection, content, check_pending=True)
        if check_format and not problem:
            problem = requirements_format_problem(content, archive_byte_limits(connection)[0])
        return problem
    return appendix_format_problem(connection, content)


class RequirementsApprovalError(ValueError):
    pass


def atomic_text_file(path, content):
    """Write via a same-directory temp file and atomic replace to avoid a partial requirements file on power loss."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent,
                                         prefix=".xuchuan_requirements-", suffix=".tmp", delete=False) as out:
            temporary = Path(out.name)
            out.write(content)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()
