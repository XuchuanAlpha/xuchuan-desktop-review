"""Local, read-only hash registry and approved submission guidance snapshots."""
import hashlib
import json
import os
import re
import stat

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import PurePosixPath

from .. import audit_trail, errors as _errors, message_templates_zh as _mt
from ..storage import stored_values as _sv
from .integrity import PACKAGE_WITNESS_PATHS, RELEASE_TARGETS

PRIMARY = RELEASE_TARGETS["bundled_guidance"]
WITNESS_FILE = "release-witnesses.tsv"
CAP = 8
MAX_SELECTED = 8
MAX_GUIDANCE_BYTES = 32768
MAX_TURN_GUIDANCE_BYTES = 65536
VERIFY = "verify_release_file"
RUNTIME_PACKAGE = "runtime_package"
RUNTIME_DIRECTORY = RELEASE_TARGETS[RUNTIME_PACKAGE]
TARGETS = RELEASE_TARGETS
ACTIVE = "active_skill_snapshot"
SHA256 = re.compile(r"[0-9a-fA-F]{64}")
# A42 (list number A40): a sealed row names its public-repository commit; a link is accepted
# when it contains the commit id. The program never resolves the source; it only displays it.
COMMIT = re.compile(r"[0-9a-fA-F]{7,64}")
MAX_SOURCE = 300
WITNESS_LIMIT = _sv.SV_INTEGRITY_SUMMARY_01
GUIDANCE_NAME = re.compile(r"xuchuan-submission-[a-z0-9-]{1,48}\.md")
RULE_NAMES = {"requirements.max_utf8_bytes", "appendix.max_utf8_bytes"}
TOOL = {
    "type": "function",
    "function": {
        "name": VERIFY,
        "description": "Compute a SHA-256 for a registered local release object. No paths.",
        "parameters": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "enum": [*TARGETS, ACTIVE]},
                "expected_sha256": {"type": "string", "pattern": "^[0-9A-Fa-f]{64}$"},
            },
            "required": ["target"],
            "additionalProperties": False,
        },
    },
}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(content):
    return hashlib.sha256(content).hexdigest()


def initialize(connection):
    connection.executescript(_sv.SV_GUIDANCE_SCHEMA)
    migrate(connection)


# A102: chain event kinds for the guidance tables, keyed by table. The reference of each
# chain event is the row key, so verification can match rows and events one to one.
CHAIN_KINDS = {
    "submission_guidance_decision": ("guidance_decision", "id"),
    "submission_guidance_judgment": ("guidance_judgment", "decision_id"),
    "submission_guidance_event": ("guidance_event", "id"),
    "submission_guidance_candidate": ("guidance_candidate", "id"),
    "submission_guidance_marker": ("guidance_marker", "id"),
}
# Shield (rule 14): every query on a guidance table is a literal string, so no identifier is
# ever interpolated into SQL. Keys: all rows, rows up to a key, one row, highest key, rows after a key.
TABLE_QUERIES = {
    "submission_guidance_decision": {
        "all": "SELECT * FROM submission_guidance_decision ORDER BY id",
        "upto": "SELECT * FROM submission_guidance_decision WHERE id<=? ORDER BY id",
        "one": "SELECT * FROM submission_guidance_decision WHERE id=?",
        "max": "SELECT coalesce(max(id),0) FROM submission_guidance_decision",
        "after": "SELECT * FROM submission_guidance_decision WHERE id>? ORDER BY id",
    },
    "submission_guidance_judgment": {
        "all": "SELECT * FROM submission_guidance_judgment ORDER BY decision_id",
        "upto": "SELECT * FROM submission_guidance_judgment WHERE decision_id<=? ORDER BY decision_id",
        "one": "SELECT * FROM submission_guidance_judgment WHERE decision_id=?",
        "max": "SELECT coalesce(max(decision_id),0) FROM submission_guidance_judgment",
        "after": "SELECT * FROM submission_guidance_judgment WHERE decision_id>? ORDER BY decision_id",
    },
    "submission_guidance_event": {
        "all": "SELECT * FROM submission_guidance_event ORDER BY id",
        "upto": "SELECT * FROM submission_guidance_event WHERE id<=? ORDER BY id",
        "one": "SELECT * FROM submission_guidance_event WHERE id=?",
        "max": "SELECT coalesce(max(id),0) FROM submission_guidance_event",
        "after": "SELECT * FROM submission_guidance_event WHERE id>? ORDER BY id",
    },
    "submission_guidance_candidate": {
        "all": "SELECT * FROM submission_guidance_candidate ORDER BY id",
        "upto": "SELECT * FROM submission_guidance_candidate WHERE id<=? ORDER BY id",
        "one": "SELECT * FROM submission_guidance_candidate WHERE id=?",
        "max": "SELECT coalesce(max(id),0) FROM submission_guidance_candidate",
        "after": "SELECT * FROM submission_guidance_candidate WHERE id>? ORDER BY id",
    },
    "submission_guidance_marker": {
        "all": "SELECT * FROM submission_guidance_marker ORDER BY id",
        "upto": "SELECT * FROM submission_guidance_marker WHERE id<=? ORDER BY id",
        "one": "SELECT * FROM submission_guidance_marker WHERE id=?",
        "max": "SELECT coalesce(max(id),0) FROM submission_guidance_marker",
        "after": "SELECT * FROM submission_guidance_marker WHERE id>? ORDER BY id",
    },
}

BASELINE_TABLES = ("submission_guidance_decision", "submission_guidance_judgment", "submission_guidance_event")
BASELINE = "guidance_baseline"
LEGACY_BOUNDARY = "legacy_decision_boundary"
OPERATIONS = {"discovered": _mt.MT_GUIDANCE_OPERATION_01, "withdrawn": _mt.MT_GUIDANCE_OPERATION_02, "approved": _mt.MT_GUIDANCE_OPERATION_03, "rejected": _mt.MT_GUIDANCE_OPERATION_04}


def row_digest(row):
    values = [value.hex() if isinstance(value, bytes) else value for value in row]
    return digest(json.dumps(values, ensure_ascii=True, separators=(",", ":")).encode("ascii"))


def table_rows(connection, table, upper=None):
    queries = TABLE_QUERIES[table]
    if upper is None:
        return connection.execute(queries["all"]).fetchall()
    return connection.execute(queries["upto"], (upper,)).fetchall()


def chain_row(connection, table, key, extra=None):
    kind = CHAIN_KINDS[table][0]
    row = connection.execute(TABLE_QUERIES[table]["one"], (key,)).fetchone()
    audit_trail.append_locked(connection, kind, "", str(key),
                              {"table": table, "row_sha256": row_digest(row), **(extra or {})})


def needs_migration(connection):
    """True when the v35.5 legacy boundary and baseline have not been recorded yet."""
    if not connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='submission_guidance_marker'"
    ).fetchone():
        return True
    return not connection.execute(
        "SELECT 1 FROM submission_guidance_marker WHERE name=?", (LEGACY_BOUNDARY,)).fetchone()


def migrate(connection):
    # A102/A104: one append-only transaction records the legacy decision boundary and a baseline
    # of every existing guidance row. Old rows and old chain records are never rewritten.
    if not needs_migration(connection):
        return
    with connection:
        audit_trail.begin_immediate(connection)
        if not needs_migration(connection):
            return
        boundary = connection.execute("SELECT coalesce(max(id),0) FROM submission_guidance_decision").fetchone()[0]
        number = connection.execute(
            "INSERT INTO submission_guidance_marker(time,name,value) VALUES (?,?,?)",
            (now(), LEGACY_BOUNDARY, str(boundary))).lastrowid
        chain_row(connection, "submission_guidance_marker", number, {"legacy_decision_boundary": boundary})
        tables = {}
        for table in BASELINE_TABLES:
            upper = connection.execute(TABLE_QUERIES[table]["max"]).fetchone()[0]
            rows = table_rows(connection, table, upper)
            tables[table] = {"count": len(rows), "max_key": upper, "sha256": baseline_digest(rows)}
        audit_trail.append_locked(connection, BASELINE, "", str(number), {"tables": tables})


def baseline_digest(rows):
    return digest("\n".join(row_digest(row) for row in rows).encode("ascii"))


def legacy_boundary(connection):
    row = connection.execute(
        "SELECT value FROM submission_guidance_marker WHERE name=? ORDER BY id LIMIT 1", (LEGACY_BOUNDARY,)
    ).fetchone()
    return int(row[0]) if row else None


def decision_origin(connection, decision_id, has_judgment):
    """A104: label for rows written before the v35.5 boundary; new rows get no label."""
    boundary = legacy_boundary(connection)
    if boundary is None or decision_id > boundary:
        return ""
    return _mt.MT_GUIDANCE_OPERATION_05 if has_judgment else _mt.MT_GUIDANCE_OPERATION_06


def event(connection, round_id, kind, detail):
    with connection:
        audit_trail.begin_immediate(connection)
        number = connection.execute(
            "INSERT INTO submission_guidance_event(round_id,time,kind,detail) VALUES (?,?,?,?)",
            (round_id, now(), kind, detail),
        ).lastrowid
        # A102 (and the A27 delivery events named in A50): every new event row is on the chain.
        chain_row(connection, "submission_guidance_event", number, {"round_id": round_id, "kind": kind})


def parse_metadata(text):
    """Chain metadata as a dict, or None when it cannot be read as one."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def verify_records(connection):
    """A102: compare the guidance rows with the baseline and their chain events.

    Returns a list of mismatch descriptions; an empty list means every row matches.
    """
    problems = []
    baseline = connection.execute(
        "SELECT metadata FROM desktop_audit_event WHERE kind=? ORDER BY id LIMIT 1", (BASELINE,)).fetchone()
    if baseline is None:
        return [_mt.MT_GUIDANCE_CHAIN_DIAGNOSTIC_01]
    tables = (parse_metadata(baseline[0]) or {}).get("tables")
    if not isinstance(tables, dict):
        return [_mt.MT_GUIDANCE_CHAIN_DIAGNOSTIC_02]
    for table, (kind, _column) in CHAIN_KINDS.items():
        expected = tables.get(table)
        if expected is not None and (not isinstance(expected, dict) or not isinstance(expected.get("max_key"), int)):
            problems.append(f"{table}{_mt.MT_GUIDANCE_CHAIN_DIAGNOSTIC_03}")
            expected = None
        upper = expected["max_key"] if expected else 0
        if expected:
            rows = table_rows(connection, table, upper)
            if len(rows) != expected["count"] or baseline_digest(rows) != expected["sha256"]:
                problems.append(f"{table}{_mt.MT_GUIDANCE_CHAIN_DIAGNOSTIC_04}")
        events = {}
        for event_id, reference, metadata in connection.execute(
                "SELECT id,reference,metadata FROM desktop_audit_event WHERE kind=? ORDER BY id", (kind,)):
            # Review fix (v35.5 r2): a damaged record or a second event for one row is reported,
            # never silently overwritten.
            data = parse_metadata(metadata)
            if data is None:
                problems.append(f"{_mt.MT_GUIDANCE_CHAIN_DIAGNOSTIC_05}{event_id}{_mt.MT_GUIDANCE_CHAIN_DIAGNOSTIC_06}")
            elif reference in events:
                problems.append(f"{table} #{reference}{_mt.MT_GUIDANCE_CHAIN_DIAGNOSTIC_07}")
            else:
                events[reference] = data.get("row_sha256")
        current = {str(row[0]): row_digest(row)
                   for row in connection.execute(TABLE_QUERIES[table]["after"], (upper,))}
        for key, checksum in current.items():
            if key not in events:
                problems.append(f"{table} #{key}{_mt.MT_GUIDANCE_CHAIN_DIAGNOSTIC_08}")
            elif events[key] != checksum:
                problems.append(f"{table} #{key}{_mt.MT_GUIDANCE_CHAIN_DIAGNOSTIC_09}")
        for key in events.keys() - current.keys():
            problems.append(f"{table} #{key}{_mt.MT_GUIDANCE_CHAIN_DIAGNOSTIC_10}")
    return problems


def read_regular(root, name, limit):
    path = root / name
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or getattr(before, "st_file_attributes", 0) & 0x400 or before.st_size > limit):
        raise _errors.make_error(ValueError, "guidance_existing_error_01", _mt.MT_GUIDANCE_ERROR_01)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        def identity(info):
            return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size,
                    info.st_mtime_ns)
        if identity(before) != identity(opened):
            raise _errors.make_error(ValueError, "guidance_existing_error_02", _mt.MT_GUIDANCE_ERROR_02)
        content = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
        if (len(content) != opened.st_size or identity(opened) != identity(after)
                or opened.st_ctime_ns != after.st_ctime_ns or identity(after) != identity(path.lstat())):
            raise _errors.make_error(ValueError, "guidance_existing_error_03", _mt.MT_GUIDANCE_ERROR_03)
    return content


def parse_guidance(raw):
    if len(raw) > MAX_GUIDANCE_BYTES:
        raise _errors.make_error(ValueError, "guidance_existing_error_04", _mt.MT_GUIDANCE_ERROR_04)
    text = raw.decode("utf-8")
    lines = text.splitlines()
    try:
        declaration = json.loads(lines[0].removeprefix("<!-- guidance: ").removesuffix(" -->"))
    except (IndexError, ValueError) as error:
        raise _errors.make_error(ValueError, "guidance_existing_error_05", _mt.MT_GUIDANCE_ERROR_05) from error
    if (not lines[0].startswith("<!-- guidance: ") or not lines[0].endswith(" -->")
            or not isinstance(declaration, dict) or set(declaration) != {"tools", "rules"}
            or not isinstance(declaration["tools"], list) or not isinstance(declaration["rules"], dict)):
        raise _errors.make_error(ValueError, "guidance_existing_error_06", _mt.MT_GUIDANCE_ERROR_06)
    if any(not isinstance(tool, str) or tool != VERIFY for tool in declaration["tools"]):
        raise _errors.make_error(ValueError, "guidance_existing_error_07", _mt.MT_GUIDANCE_ERROR_07)
    for name, value in declaration["rules"].items():
        if name not in RULE_NAMES or type(value) is not int or not 1 <= value <= 65536:
            raise _errors.make_error(ValueError, "guidance_existing_error_08", _mt.MT_GUIDANCE_ERROR_08)
    text = text.partition("\n")[2]
    if not text.strip():
        raise _errors.make_error(ValueError, "guidance_existing_error_09", _mt.MT_GUIDANCE_ERROR_09)
    return text, declaration["rules"]


def candidates(root, connection):
    files = sorted(path.name for path in root.iterdir() if GUIDANCE_NAME.fullmatch(path.name))
    return sorted(set(files) | set(active(connection)))


def active(connection):
    rows = connection.execute("""
        SELECT d.name,d.id,d.sha256,d.content FROM submission_guidance_decision d
        JOIN (SELECT name,max(id) id FROM submission_guidance_decision
              WHERE decision='approved' GROUP BY name) a ON d.id=a.id
        ORDER BY d.name
    """)
    return {name: (number, checksum, content) for name, number, checksum, content in rows}


def approved_snapshots(registry, names=None):
    selected = [name for name in sorted(registry) if names is None or name in names]
    return tuple(Snapshot(name, *registry[name]) for name in selected[:MAX_SELECTED])


def candidate(root, name):
    if not GUIDANCE_NAME.fullmatch(name):
        raise _errors.make_error(ValueError, "guidance_existing_error_10", _mt.MT_GUIDANCE_ERROR_10)
    return read_regular(root, name, MAX_GUIDANCE_BYTES)


def decide(connection, name, raw, approved, proposer, approver, summary, *, judgment=None):
    if not GUIDANCE_NAME.fullmatch(name) or len(raw) > MAX_GUIDANCE_BYTES:
        raise _errors.make_error(ValueError, "guidance_existing_error_11", _mt.MT_GUIDANCE_ERROR_11)
    if not (1 <= len(proposer) <= 100 and 1 <= len(approver) <= 100 and 1 <= len(summary) <= 500):
        raise _errors.make_error(ValueError, "guidance_existing_error_12", _mt.MT_GUIDANCE_ERROR_12)
    if approved:
        parse_guidance(raw)
        # A104: no path approves without a complete judgment.
        if judgment is None:
            raise _errors.make_error(ValueError, "guidance_existing_error_13", _mt.MT_GUIDANCE_ERROR_13)
    if judgment is not None:
        opinion, answer, choices, extra_confirmed = judgment
        if not isinstance(opinion, str) or not isinstance(answer, str):
            raise _errors.make_error(ValueError, "guidance_existing_error_14", _mt.MT_GUIDANCE_ERROR_14)
        if (not isinstance(choices, (tuple, list)) or len(choices) != 3
                or any(choice not in {_sv.SV_GUIDANCE_JUDGMENT_01, _sv.SV_GUIDANCE_JUDGMENT_02} for choice in choices)):
            raise _errors.make_error(ValueError, "guidance_existing_error_15", _mt.MT_GUIDANCE_ERROR_15)
        if bool(extra_confirmed) != (approved and _sv.SV_GUIDANCE_JUDGMENT_01 in choices):
            raise _errors.make_error(ValueError, "guidance_existing_error_16", _mt.MT_GUIDANCE_ERROR_16)
    checksum = digest(raw)
    with connection:
        audit_trail.begin_immediate(connection)
        approved_before = active(connection).get(name)
        number = connection.execute("""
            INSERT INTO submission_guidance_decision
                (name,sha256,content,decision,proposer,approver,summary,created_at)
            VALUES (?,?,?,?,?,?,?,?)
        """, (name, checksum, raw, "approved" if approved else "rejected",
              proposer, approver, summary, now())).lastrowid
        if judgment is not None:
            connection.execute("""
                INSERT INTO submission_guidance_judgment
                    (decision_id,opinion,answer,expression,memory,identity,extra_confirmed)
                VALUES (?,?,?,?,?,?,?)
            """, (number, opinion, answer, *choices, int(extra_confirmed)))
        # A102: one chain event per decision, in the same transaction as the rows.
        chain_row(connection, "submission_guidance_decision", number, {
            "name": name, "content_sha256": checksum, "decision": "approved" if approved else "rejected",
            "answers": list(choices) if judgment is not None else None,
            "extra_confirmed": int(extra_confirmed) if judgment is not None else None,
            "opinion_sha256": digest(opinion.encode("utf-8")) if judgment is not None else None,
            "answer_sha256": digest(answer.encode("utf-8")) if judgment is not None else None,
        })
        if judgment is not None:
            chain_row(connection, "submission_guidance_judgment", number, {"decision_id": number})
        record_candidate(connection, name, approved_before[1] if approved_before else "", checksum,
                         "approved" if approved else "rejected")
    return number


def record_candidate(connection, name, approved_sha256, candidate_sha256, operation):
    """A104: append one pending-candidate record (inside the caller's transaction) and chain it."""
    count = connection.execute("""
        SELECT count(*) FROM submission_guidance_candidate
        WHERE name=? AND candidate_sha256=? AND operation=?
    """, (name, candidate_sha256, operation)).fetchone()[0] + 1
    number = connection.execute("""
        INSERT INTO submission_guidance_candidate
            (time,name,approved_sha256,candidate_sha256,operation,count) VALUES (?,?,?,?,?,?)
    """, (now(), name, approved_sha256, candidate_sha256, operation, count)).lastrowid
    chain_row(connection, "submission_guidance_candidate", number, {
        "name": name, "approved_sha256": approved_sha256, "candidate_sha256": candidate_sha256,
        "operation": operation, "count": count})
    return number


def latest_candidate(connection, name):
    return connection.execute("""
        SELECT id,approved_sha256,candidate_sha256,operation,count,time FROM submission_guidance_candidate
        WHERE name=? ORDER BY id DESC LIMIT 1
    """, (name,)).fetchone()


def discover(connection, root):
    """A104: record each disk candidate that differs from the approved version.

    A file's state continues while its newest record is for the same candidate hash; a new
    record is appended only when the disk hash differs from that newest record's hash.
    """
    found = []
    approved = active(connection)
    for name in sorted(path.name for path in root.iterdir() if GUIDANCE_NAME.fullmatch(path.name)):
        try:
            checksum = digest(candidate(root, name))
        except (OSError, ValueError):
            continue
        current = approved[name][1] if name in approved else ""
        if checksum == current:
            continue
        if note_candidate(connection, name, checksum, current):
            found.append(name)
    return found


def note_candidate(connection, name, checksum, current=None):
    """A104: record a discovered candidate unless its newest record already has this hash."""
    with connection:
        audit_trail.begin_immediate(connection)
        if current is None:
            approved = active(connection).get(name)
            current = approved[1] if approved else ""
        latest = latest_candidate(connection, name)
        if latest is None or latest[2] != checksum:
            record_candidate(connection, name, current, checksum, "discovered")
            return True
    return False


def candidate_state(connection, name, checksum):
    """A104: current state of (file, candidate hash), derived from the append-only records."""
    latest = latest_candidate(connection, name)
    if latest is None or latest[2] != checksum:
        return None
    _, _, _, operation, count, when = latest
    return {"operation": operation, "label": OPERATIONS[operation], "count": count, "time": when}


def withdraw(connection, name, checksum):
    """A104: take a pending candidate off the list. No decision row; the disk file is untouched."""
    with connection:
        audit_trail.begin_immediate(connection)
        latest = latest_candidate(connection, name)
        if latest is None or latest[2] != checksum or latest[3] != "discovered":
            raise _errors.make_error(ValueError, "guidance_existing_error_17", _mt.MT_GUIDANCE_ERROR_17)
        approved = active(connection).get(name)
        record_candidate(connection, name, approved[1] if approved else "", checksum, "withdrawn")
    return candidate_state(connection, name, checksum)


@dataclass(frozen=True)
class Snapshot:
    name: str
    version: int
    sha256: str
    raw: bytes


def freeze(registry, enabled, names=None):
    if not enabled:
        return (), _sv.SV_GUIDANCE_LOAD_01
    snapshots, skipped, declarations = [], [], {}
    selected = sorted(set(names if names is not None else registry))
    if not selected:
        return (), _sv.SV_GUIDANCE_LOAD_02
    if len(selected) > MAX_SELECTED:
        raise _errors.make_error(ValueError, "guidance_selection_count", _sv.SV_TPL_PASSTHROUGH, detail=f"{_mt.MT_GUIDANCE_ERROR_18}{MAX_SELECTED}{_mt.MT_GUIDANCE_ERROR_19}")
    for name in selected:
        if name not in registry:
            skipped.append(f"{name}{_sv.SV_GUIDANCE_LOAD_03}")
            continue
        version, expected, raw = registry[name]
        if not isinstance(raw, bytes) or digest(raw) != expected:
            skipped.append(f"{name}{_sv.SV_GUIDANCE_LOAD_04}")
            continue
        try:
            _, rules = parse_guidance(raw)
        except ValueError as error:
            skipped.append(f"{name}：{error}")
            continue
        for rule, value in rules.items():
            if rule in declarations and declarations[rule][0] != value:
                raise _errors.make_error(ValueError, "guidance_selection_conflict", _sv.SV_TPL_PASSTHROUGH, detail=f"{_mt.MT_GUIDANCE_ERROR_20}{declarations[rule][1]} / {name} · {rule}{_mt.MT_GUIDANCE_ERROR_21}")
            declarations[rule] = (value, name)
        snapshots.append(Snapshot(name, version, expected, raw))
    if sum(len(item.raw) for item in snapshots) > MAX_TURN_GUIDANCE_BYTES:
        raise _errors.make_error(ValueError, "guidance_existing_error_22", _mt.MT_GUIDANCE_ERROR_22)
    status = _sv.SV_GUIDANCE_LOAD_05 if snapshots else _sv.SV_GUIDANCE_LOAD_06
    if skipped:
        status += _sv.SV_GUIDANCE_LOAD_07 + "；".join(skipped)
    return tuple(snapshots), status


def witness_values(root, version):
    try:
        text = read_regular(root, WITNESS_FILE, 131072).decode("utf-8-sig")
    except FileNotFoundError:
        return {}, _sv.SV_GUIDANCE_VERDICT_01
    except (OSError, ValueError):
        return {}, _sv.SV_GUIDANCE_VERDICT_02
    values = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) == 4:
            # Sealed row: version, file, sealed SHA-256, source (public-repository commit id or link).
            release, name, checksum, source = fields
            if release not in {version, "v" + version} or (name not in TARGETS.values() and name not in PACKAGE_WITNESS_PATHS):
                continue
            source = source.strip()
            if (not SHA256.fullmatch(checksum) or len(source) > MAX_SOURCE
                    or not COMMIT.search(source) or not source.isprintable()):
                return {}, _sv.SV_GUIDANCE_VERDICT_03
            values.setdefault(name, {}).setdefault(_sv.SV_GUIDANCE_VERDICT_04 + source, {})[checksum.lower()] = ""
            continue
        if len(fields) != 7:
            return {}, _sv.SV_GUIDANCE_VERDICT_03
        release, name, checksum, witness, date, method, note = fields
        if release not in {version, "v" + version} or (name not in TARGETS.values() and name not in PACKAGE_WITNESS_PATHS):
            continue
        if not SHA256.fullmatch(checksum) or not (witness and date and method):
            if note == _sv.SV_GUIDANCE_VERDICT_05 and not checksum:
                continue
            return {}, _sv.SV_GUIDANCE_VERDICT_03
        if any(len(field) > 160 for field in (witness, date, method)):
            return {}, _sv.SV_GUIDANCE_VERDICT_06
        values.setdefault(name, {}).setdefault(witness, {})[checksum.lower()] = date
    return values, _sv.SV_GUIDANCE_VERDICT_07


def package_digest(files):
    # The caller supplies published relative paths, not paths relative to the working directory.
    inventory = "".join(f"{name}\t{checksum}\n" for name, checksum in sorted(files.items()))
    return digest(inventory.encode("utf-8"))


def package_path(name):
    path = PurePosixPath(name)
    return (len(path.parts) > 1 and path.parts[0] == RUNTIME_DIRECTORY
            and path.as_posix() == name and ".." not in path.parts
            and "__pycache__" not in path.parts and path.suffix == ".py"
            and name.isprintable() and "\\" not in name and ":" not in name)


def package_directory_identity(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise _errors.make_error(ValueError, "guidance_existing_error_23", _mt.MT_GUIDANCE_ERROR_23)
    return info.st_dev, info.st_ino, info.st_mode, info.st_ctime_ns


def package_inventory(root):
    found, problems = {}, set()

    def scan(directory, ancestors):
        identity = directory.relative_to(root).as_posix() + "/"
        try:
            state = (*ancestors, (directory, package_directory_identity(directory)))
            for child in sorted(directory.iterdir()):
                if child.name == "__pycache__":
                    continue
                name = child.relative_to(root).as_posix()
                try:
                    info = child.lstat()
                    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                        problems.add(name if child.suffix == ".py" else name + "/")
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        scan(child, state)
                    elif child.suffix == ".py":
                        found[name] = None
                        if package_path(name) and all(package_directory_identity(path) == saved
                                                      for path, saved in state):
                            raw = read_regular(directory, child.name, 2_000_000)
                            if all(package_directory_identity(path) == saved for path, saved in state):
                                found[name] = digest(raw)
                except (OSError, ValueError):
                    problems.add(name)
            if any(package_directory_identity(path) != saved for path, saved in state):
                problems.add(identity)
                for name in found:
                    if name.startswith(identity):
                        found[name] = None
        except (OSError, ValueError):
            problems.add(identity)

    scan(root / RUNTIME_DIRECTORY, ())
    return found, problems


def package_rows(root, manifest):
    hashes = manifest.get("integrity_files")
    expected = {}
    problems = set()
    if isinstance(hashes, dict):
        for name, checksum in hashes.items():
            if not name.startswith(RUNTIME_DIRECTORY + "/"):
                continue
            if not package_path(name) or not isinstance(checksum, str) or not SHA256.fullmatch(checksum):
                problems.add(name)
            else:
                expected[name] = checksum.lower()
    actual, scan_problems = package_inventory(root)
    problems.update(scan_problems)

    def item(name, computed, expected, match):
        return {"target": RUNTIME_PACKAGE, "file": name, "sha256": computed, "expected": expected,
                "witnesses": [], "status": _sv.SV_GUIDANCE_VERDICT_08 if match else _sv.SV_GUIDANCE_INTEGRITY_STATUS_001}

    aggregate_name = RUNTIME_DIRECTORY + "/"
    files = []
    for name in sorted((expected.keys() | actual.keys() | problems) - {aggregate_name}):
        computed = actual.get(name)
        checksum = expected.get(name)
        files.append(item(name, computed, checksum, name not in problems and
                          computed is not None and computed == checksum))
    total = package_digest(actual) if actual and not problems and all(actual.values()) else None
    expected_total = manifest.get("runtime_package_sha256")
    if not isinstance(expected_total, str) or not SHA256.fullmatch(expected_total):
        expected_total = None
    else:
        expected_total = expected_total.lower()
    overall = item(aggregate_name, total, expected_total,
                   bool(total and expected and total == expected_total and
                        all(row["status"] == _sv.SV_GUIDANCE_VERDICT_08 for row in files)))
    return [overall, *files]



def witness_sources(witnesses, name):
    return [
        {"source": name_record, "date": date, "sha256": check}
        for name_record, checks in sorted(witnesses.get(name, {}).items())
        for check, date in sorted(checks.items())
    ]


def integrity(root, version, snapshots, targets=None):
    content_hashes = {}
    manifest = {}
    for target, name in TARGETS.items():
        if target == RUNTIME_PACKAGE:
            continue
        if targets is not None and target not in targets and target != "manifest":
            continue
        try:
            raw = read_regular(root, name, 2_000_000)
            content_hashes[target] = digest(raw)
            if target == "manifest":
                manifest = json.loads(raw)
                if not isinstance(manifest, dict):
                    manifest = {}
        except (OSError, ValueError):
            continue
    hashes = manifest.get("integrity_files")
    hashes = hashes if isinstance(hashes, dict) else {}
    witnesses, witness_status = witness_values(root, version) if targets != {ACTIVE} else ({}, _sv.SV_GUIDANCE_VERDICT_09)
    rows = []
    for target, name in TARGETS.items():
        if target == RUNTIME_PACKAGE:
            if targets is None or target in targets:
                package = package_rows(root, manifest if manifest.get("version") == version else {})
                for row in package:
                    if row["file"] not in PACKAGE_WITNESS_PATHS:
                        continue
                    row["witnesses"] = witness_sources(witnesses, row["file"])
                    if any(row["sha256"] != source["sha256"] for source in row["witnesses"]):
                        row["status"] = _sv.SV_GUIDANCE_INTEGRITY_STATUS_001
                rows.extend(package)
            continue
        if targets is not None and target not in targets:
            continue
        result = content_hashes.get(target)
        expected = hashes.get(name) if manifest.get("version") == version else None
        if not isinstance(expected, str) or not SHA256.fullmatch(expected):
            expected = None
        else:
            expected = expected.lower()
        sources = witness_sources(witnesses, name)
        checks = ([expected] if expected else []) + [row["sha256"] for row in sources]
        # Review fix (v35.5 r2): a file with an expected value that is missing, not a regular file
        # or unreadable counts as a mismatch so integrity alerts are not skipped.
        status = (_sv.SV_GUIDANCE_INTEGRITY_STATUS_001 if checks and (result is None or any(result != check for check in checks))
                  else _sv.SV_GUIDANCE_VERDICT_08 if result and checks else _sv.SV_GUIDANCE_VERDICT_10)
        rows.append({"target": target, "file": name, "sha256": result, "expected": expected,
                     "witnesses": sources, "status": status})
    for item in snapshots:
        computed = digest(item.raw) if isinstance(item.raw, bytes) else None
        rows.append({"target": ACTIVE, "file": item.name, "sha256": computed,
                     "expected": item.sha256, "witnesses": [],
                     "status": _sv.SV_GUIDANCE_VERDICT_08 if computed == item.sha256 else _sv.SV_GUIDANCE_INTEGRITY_STATUS_001})
    return rows, witness_status


UNREADABLE = _sv.SV_INTEGRITY_SUMMARY_02


# A101: each integrity row says what it compares, so two rows for one file can be told apart.
SOURCE_LABELS = {False: _sv.SV_INTEGRITY_SUMMARY_03, True: _sv.SV_INTEGRITY_SUMMARY_04}


def summary(report):
    rows, witness_status = report
    return {_sv.SV_INTEGRITY_SUMMARY_05: now(), _sv.SV_INTEGRITY_SUMMARY_06: _sv.SV_INTEGRITY_SUMMARY_07,
            _sv.SV_INTEGRITY_SUMMARY_08: witness_status,
            _sv.SV_INTEGRITY_SUMMARY_09: WITNESS_LIMIT,
            _sv.SV_FLOW_FILE_SECURITY_EVENT_001: [{_sv.SV_FLOW_FILE_SECURITY_EVENT_001: row["file"], _sv.SV_INTEGRITY_SUMMARY_10: (_sv.SV_INTEGRITY_SUMMARY_11 if row["target"] == RUNTIME_PACKAGE and not row["witnesses"]
                                                             else SOURCE_LABELS[row["target"] == ACTIVE]), _sv.SV_MODEL_CONTEXT_PROTOCOL_003: row["status"],
                    _sv.SV_INTEGRITY_SUMMARY_12: (row["sha256"] or "")[:8],
                    **({_sv.SV_INTEGRITY_SUMMARY_13: UNREADABLE} if row["sha256"] is None and row["status"] == _sv.SV_GUIDANCE_INTEGRITY_STATUS_001 else {}),
                    _sv.SV_INTEGRITY_SUMMARY_14: [{_sv.SV_INTEGRITY_SUMMARY_15: item["source"], _sv.SV_INTEGRITY_SUMMARY_16: item["date"],
                               _sv.SV_INTEGRITY_SUMMARY_12: item["sha256"][:8]} for item in row["witnesses"][:8]]}
                   for row in rows]}


def verify(connection, root, turn, arguments):
    used, admitted = audit_trail.reserve_check(connection, turn.round_id, CAP)
    result = {"used": used, "limit": CAP}
    try:
        if not admitted:
            raise _errors.make_error(ValueError, "guidance_existing_error_24", _mt.MT_GUIDANCE_ERROR_24)
        if not isinstance(arguments, str) or len(arguments) > 512:
            raise _errors.make_error(ValueError, "guidance_existing_error_25", _mt.MT_GUIDANCE_ERROR_25)
        request = json.loads(arguments)
        if not isinstance(request, dict) or set(request) - {"target", "expected_sha256"}:
            raise _errors.make_error(ValueError, "guidance_existing_error_26", _mt.MT_GUIDANCE_ERROR_26)
        target = request.get("target")
        if not isinstance(target, str) or target not in (*TARGETS, ACTIVE):
            raise _errors.make_error(ValueError, "guidance_existing_error_27", _mt.MT_GUIDANCE_ERROR_27)
        result["target"] = target
        supplied = request.get("expected_sha256")
        if "expected_sha256" in request and (not isinstance(supplied, str) or not SHA256.fullmatch(supplied)):
            raise _errors.make_error(ValueError, "guidance_existing_error_28", _mt.MT_GUIDANCE_ERROR_28)
        rows, witness_status = integrity(root, turn.version, turn.check_snapshots, {target})
        rows = [row for row in rows if row["target"] == target]
        result["files"] = []
        for row in rows:
            expected, computed = row["expected"], row["sha256"]
            source = (_mt.MT_GUIDANCE_VERIFICATION_RECEIPT_01 if target == ACTIVE else _mt.MT_GUIDANCE_VERIFICATION_RECEIPT_02) if expected else None
            witnesses = row["witnesses"]
            sealed = next((item for item in witnesses if item["source"].startswith(_sv.SV_GUIDANCE_VERDICT_04)), None)
            witness = sealed or (witnesses[0] if witnesses else None)
            if witness:
                expected = witness["sha256"]
                source = _mt.MT_GUIDANCE_VERIFICATION_RECEIPT_03 + witness["source"]
            expected_by_agent = (supplied.lower() if supplied and
                                 (target != RUNTIME_PACKAGE or row["file"] == RUNTIME_DIRECTORY + "/") else None)
            if target == RUNTIME_PACKAGE:
                result["witness_status"] = _mt.MT_GUIDANCE_VERIFICATION_RECEIPT_04
            elif target != ACTIVE:
                result["witness_status"] = witness_status
                result["witness_limit"] = WITNESS_LIMIT + _mt.MT_GUIDANCE_VERIFICATION_RECEIPT_05
            entry = {
                "name": row["file"], "sha256": computed, "expected_sha256": expected,
                "expected_source": source, "match": {_sv.SV_GUIDANCE_VERDICT_08: True, _sv.SV_GUIDANCE_INTEGRITY_STATUS_001: False}.get(row["status"]),
                "agent_expected_sha256": expected_by_agent,
                "agent_match": computed == expected_by_agent if computed and expected_by_agent else None,
            }
            if witnesses:
                entry.update(manifest_expected_sha256=row["expected"], witness_values=witnesses)
            result["files"].append(entry)
        if not rows:
            raise _errors.make_error(ValueError, "guidance_existing_error_29", _mt.MT_GUIDANCE_ERROR_29)
    except json.JSONDecodeError:
        result[_mt.MT_FLOW_MEMORY_PARSE_ERROR_KEY_001] = _mt.MT_GUIDANCE_VERIFICATION_RECEIPT_06
    except ValueError as error:
        result[_mt.MT_FLOW_MEMORY_PARSE_ERROR_KEY_001] = str(error)
    if "files" in result and _mt.MT_FLOW_MEMORY_PARSE_ERROR_KEY_001 not in result:
        checks = [_sv.SV_GUIDANCE_VERDICT_08 if row["match"] is True else _sv.SV_GUIDANCE_INTEGRITY_STATUS_001 if row["match"] is False else _sv.SV_GUIDANCE_VERDICT_10
                  for row in result["files"]]
        result["result"] = "、".join(checks)
        agent_rows = [row for row in result["files"] if row["agent_expected_sha256"] is not None]
        if agent_rows:
            agent_checks = [
                _sv.SV_GUIDANCE_VERDICT_08 if row["agent_match"] is True
                else _sv.SV_GUIDANCE_INTEGRITY_STATUS_001 if row["agent_match"] is False
                else _sv.SV_GUIDANCE_VERDICT_10
                for row in agent_rows
            ]
            result["agent_result"] = "、".join(agent_checks)
    verdict = result.get(_mt.MT_FLOW_MEMORY_PARSE_ERROR_KEY_001, result.get("result", _sv.SV_GUIDANCE_LOG_02))
    if "agent_result" in result:
        verdict = f"{verdict} · {_sv.SV_GUIDANCE_LOG_06}{result['agent_result']}"
    log = f"{result.get('target', _sv.SV_GUIDANCE_LOG_01)} · {verdict} · {result['used']}/{CAP}"
    if result.get("files"):
        hashes = [
            f"{row['name']} {(row['sha256'] or '')[:8]} · "
            f"{row['expected_source'] or _sv.SV_GUIDANCE_LOG_03} {(row['expected_sha256'] or '')[:8]}"
            + (f" · {_sv.SV_GUIDANCE_LOG_06}{row['agent_expected_sha256'][:8]}" if row["agent_expected_sha256"] else "")
            for row in result["files"]
        ]
        log += " · " + "；".join(hashes)
    event(connection, turn.round_id, _sv.SV_GUIDANCE_LOG_04, log)
    turn.records.append(f"{_sv.SV_GUIDANCE_LOG_05}{log}")
    return json.dumps(result, ensure_ascii=False)


@dataclass
class Turn:
    version: str
    round_id: str
    snapshots: tuple
    state: str
    records: list
    check_snapshots: tuple = ()
    last_report: object = None
    # A102: (request_id, raw-response SHA-256) of the newest chat request that got a reply.
    last_reply: tuple = None
