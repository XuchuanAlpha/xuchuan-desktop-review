"""Backups, restore, the single-instance lock, compaction and local file metadata."""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import tempfile
from uuid import uuid4

from .. import config
from .db import (
    SCHEMA_VERSION,
    has_user_tables,
    schema_version,
    validate_database,
    validate_xuchuan_schema,
)
from .. import errors as _errors
from .. import message_templates_zh as _mt
from . import stored_values as _sv

DB_SIDECAR_SUFFIXES = ("-wal", "-shm", "-journal")
RESTORE_MARKER_NAME = ".xuchuan-restore-in-progress.json"


class RestoreUnresolvedError(OSError):
    """Raised when restore fails after modifying live files and rollback cannot be verified."""
    pass


def local_metadata(path):
    info = path.lstat()
    return {
        _sv.SV_BACKUP_METADATA_RECORD_008: path.name,
        _sv.SV_BACKUP_METADATA_RECORD_006: _sv.SV_FLOW_BACKUP_ENTRY_TYPE_001 if stat.S_ISLNK(info.st_mode) else _sv.SV_FLOW_BACKUP_ENTRY_TYPE_002 if stat.S_ISDIR(info.st_mode) else _sv.SV_FLOW_BACKUP_METADATA_001,
        _sv.SV_BACKUP_METADATA_RECORD_010: datetime.fromtimestamp(info.st_mtime).isoformat(sep=" ", timespec="seconds"),
        _sv.SV_BACKUP_METADATA_RECORD_001: info.st_size,
    }


def backup_inventory(directory):
    try:
        if (directory.is_symlink() or getattr(directory, "is_junction", lambda: False)()
            or not directory.resolve().is_relative_to(config.DATABASE.parent.resolve())):
            return {_sv.SV_MODEL_CONTEXT_PROTOCOL_003: _sv.SV_BACKUP_METADATA_RECORD_007}
        entries = [local_metadata(path) for path in sorted(directory.iterdir())]
    except FileNotFoundError:
        entries = []
    except OSError:
        return {_sv.SV_MODEL_CONTEXT_PROTOCOL_003: _sv.SV_BACKUP_METADATA_RECORD_012}
    counts = {}
    for entry in entries:
        prefix = entry[_sv.SV_BACKUP_METADATA_RECORD_008].partition("-")[0]
        if prefix in ("hour", "day", "manual") and entry[_sv.SV_BACKUP_METADATA_RECORD_006] == _sv.SV_FLOW_BACKUP_METADATA_001:
            counts[prefix] = counts.get(prefix, 0) + 1
    files = [entry for entry in entries if entry[_sv.SV_BACKUP_METADATA_RECORD_006] == _sv.SV_FLOW_BACKUP_METADATA_001]
    oldest = min(files, key=lambda entry: entry[_sv.SV_BACKUP_METADATA_RECORD_010], default=None)
    return {_sv.SV_BACKUP_METADATA_RECORD_003: counts, _sv.SV_BACKUP_METADATA_RECORD_009: oldest, _sv.SV_FLOW_BACKUP_INVENTORY_FIELD_002: entries[:80],
            _sv.SV_FLOW_BACKUP_INVENTORY_FIELD_001: len(entries), _sv.SV_BACKUP_METADATA_RECORD_002: 80}


class InstanceBusy(Exception):
    pass


@contextmanager
def desktop_lock(directory):
    # Keep the file in place. The OS drops the lock when the process exits.
    with (directory / ".xuchuan.lock").open("a+b") as lock:
        if lock.seek(0, os.SEEK_END) == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            if isinstance(error, BlockingIOError) or error.errno in (11, 13):
                raise InstanceBusy from error
            raise
        yield


def _db_file_set(database):
    return (database, *(database.with_name(database.name + suffix) for suffix in DB_SIDECAR_SUFFIXES))


def restore_marker_path(database):
    return database.parent / RESTORE_MARKER_NAME


def _parse_archive_entries(database, raw_entries):
    expected_keys = {path.name for path in _db_file_set(database)}
    entries = []
    seen = set()
    if not isinstance(raw_entries, list):
        return entries, False
    complete = True
    for item in raw_entries:
        if not isinstance(item, dict):
            complete = False
            continue
        name = item.get("name")
        files = item.get("files")
        if (
            not isinstance(name, str)
            or not name
            or "/" in name
            or "\\" in name
            or name in (".", "..")
            or name in seen
            or not isinstance(files, dict)
            or set(files.keys()) != expected_keys
            or not all(v is None or (isinstance(v, str) and len(v) == 64) for v in files.values())
        ):
            complete = False
            continue
        seen.add(name)
        entries.append({"name": name, "files": dict(files)})
    return entries, complete


def _verify_archive_entry(database, entry):
    archive_dir = database.parent / entry["name"]
    if not archive_dir.is_dir():
        return False
    files = entry["files"]
    expected_present = {name for name, digest in files.items() if digest is not None}
    try:
        actual_names = {p.name for p in archive_dir.iterdir()}
        if actual_names != expected_present:
            return False
        return _verify_file_set(archive_dir / database.name, files)
    except OSError:
        return False


def read_restore_marker(database):
    marker = restore_marker_path(database)
    if not marker.exists() and not marker.is_symlink():
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("state") == "in_progress":
            entries, parse_complete = _parse_archive_entries(database, data.get("archive_entries"))
            all_names = [e["name"] for e in entries]
            declared_archives = data.get("archives")
            declared_latest = data.get("archive")
            names_consistent = (
                isinstance(declared_archives, list)
                and declared_archives == all_names
                and declared_latest == (all_names[-1] if all_names else "")
            )
            prior_incomplete = bool(data.get("prior_incomplete"))
            record_complete = parse_complete and names_consistent and not prior_incomplete
            verified_flag = data.get("archive_verified") is True
            valid_names = [e["name"] for e in entries if _verify_archive_entry(database, e)]
            if verified_flag and record_complete and entries and len(valid_names) == len(entries):
                return {
                    "valid": True,
                    "complete": True,
                    "archive": "\n".join(all_names),
                    "archives": all_names,
                    "entries": entries,
                }
            return {
                "valid": False,
                "complete": record_complete,
                "archive": "",
                "archives": valid_names,
                "entries": entries,
            }
    except (OSError, UnicodeError, ValueError):
        pass
    return {"valid": False, "complete": False, "archive": "", "archives": [], "entries": []}


def _write_marker_bytes(database, payload_bytes):
    marker = restore_marker_path(database)
    tmp = database.parent / f".restore-marker-{uuid4().hex}.tmp"
    try:
        with tmp.open("wb") as handle:
            handle.write(payload_bytes)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, marker)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def _restore_or_clear_marker(database, prior_marker_bytes):
    if prior_marker_bytes is None:
        restore_marker_path(database).unlink(missing_ok=True)
    else:
        _write_marker_bytes(database, prior_marker_bytes)


def _confirm_marker_restored(database, prior_marker_bytes):
    marker = restore_marker_path(database)
    try:
        if prior_marker_bytes is None:
            return not marker.exists() and not marker.is_symlink()
        return marker.is_file() and marker.read_bytes() == prior_marker_bytes
    except OSError:
        return False


def _write_restore_marker(
    database, entries, *, archive_verified, prior_incomplete=False, prior_marker_bytes, new_archive=None
):
    archives = [e["name"] for e in entries]
    payload = json.dumps(
        {
            "state": "in_progress",
            "archive_verified": bool(archive_verified),
            "prior_incomplete": bool(prior_incomplete),
            "archive": archives[-1] if archives else "",
            "archives": archives,
            "archive_entries": entries,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    published = False
    try:
        _write_marker_bytes(database, payload)
        published = True
        marker_path = restore_marker_path(database)
        if not marker_path.is_file() or marker_path.read_bytes() != payload:
            raise OSError("restore marker byte readback mismatch")
        verified = read_restore_marker(database)
        if verified is None:
            raise OSError("restore marker missing after write")
        if archive_verified and (not verified["valid"] or verified["archives"] != archives):
            raise OSError("restore marker verification failed")
    except OSError as error:
        safe_to_remove_new_archive = not published
        if published:
            try:
                _restore_or_clear_marker(database, prior_marker_bytes)
                safe_to_remove_new_archive = _confirm_marker_restored(database, prior_marker_bytes)
            except OSError:
                safe_to_remove_new_archive = False
        if safe_to_remove_new_archive and new_archive is not None:
            shutil.rmtree(new_archive, ignore_errors=True)
        raise _errors.make_error(
            OSError, "backup_restore_marker_failed", _mt.MT_BACKUP_UI_ERROR_004
        ) from error


def _create_and_verify_archive(database, archive_name, expected_snapshot):
    """Create a new archive exclusively, copy all live files, and verify every byte before touching live files."""
    archive = database.parent / archive_name
    archive.mkdir()
    try:
        for path in _db_file_set(database):
            if expected_snapshot[path.name] is not None:
                shutil.copy2(path, archive / path.name)
        if not _verify_file_set(archive / database.name, expected_snapshot):
            raise OSError("archive verification mismatch")
        return archive
    except OSError:
        shutil.rmtree(archive, ignore_errors=True)
        raise


def _file_sha256_chunked(path, chunk_size=65536):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _snapshot_file_set(database):
    snapshot = {}
    for path in _db_file_set(database):
        if path.is_file():
            snapshot[path.name] = _file_sha256_chunked(path)
        else:
            snapshot[path.name] = None
    return snapshot


def _verify_file_set(database, expected_snapshot):
    for path in _db_file_set(database):
        expected = expected_snapshot[path.name]
        if expected is None:
            if path.exists() or path.is_symlink():
                return False
        else:
            if not path.is_file() or _file_sha256_chunked(path) != expected:
                return False
    return True


@contextmanager
def _isolated_copy_for_probe(path):
    with tempfile.TemporaryDirectory(prefix="xuchuan-probe-") as tmpdir:
        tmp_root = Path(tmpdir)
        probe_main = tmp_root / path.name
        shutil.copy2(path, probe_main)
        for suffix in DB_SIDECAR_SUFFIXES:
            sidecar = path.with_name(path.name + suffix)
            if sidecar.is_file():
                shutil.copy2(sidecar, tmp_root / sidecar.name)
        yield probe_main


def probe_database_isolated(path):
    """Probe an uncertain SQLite file on an isolated copy so the live folder sees zero writes."""
    with _isolated_copy_for_probe(path) as probe_main:
        with closing(sqlite3.connect(probe_main.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            validate_database(conn)
            found_version = schema_version(conn)
            if found_version > SCHEMA_VERSION:
                return ("newer_schema", found_version)
            if not has_user_tables(conn):
                return ("no_tables", found_version)
            try:
                validate_xuchuan_schema(conn)
            except sqlite3.DatabaseError:
                return ("invalid_schema", found_version)
            return ("ok", found_version)


def backup_conversation_count(path):
    """Return the conversation row count from a read-only isolated copy, or None if unreadable."""
    try:
        with _isolated_copy_for_probe(path) as probe_main:
            with closing(sqlite3.connect(probe_main.resolve().as_uri() + "?mode=ro", uri=True)) as snapshot:
                return snapshot.execute("SELECT count(*) FROM conversation").fetchone()[0]
    except (OSError, sqlite3.Error, ValueError):
        return None


def _verify_restore_file(path):
    with _isolated_copy_for_probe(path) as probe_main:
        with closing(sqlite3.connect(probe_main.resolve().as_uri() + "?mode=ro", uri=True)) as snapshot:
            validate_database(snapshot)
            found_version = schema_version(snapshot)
            if found_version > SCHEMA_VERSION:
                raise _errors.make_error(
                    ValueError,
                    "backup_restore_newer_schema",
                    _mt.MT_TPL_BACKUP_003,
                    found=found_version,
                    current=SCHEMA_VERSION,
                )
            validate_xuchuan_schema(snapshot, error_cls=ValueError)


def _rollback_original_set(database, archive, expected_snapshot):
    try:
        intact = {}
        for path in _db_file_set(database):
            expected = expected_snapshot[path.name]
            intact[path.name] = (
                expected is not None
                and path.is_file()
                and _file_sha256_chunked(path) == expected
            )
        for path in _db_file_set(database):
            if intact[path.name]:
                continue
            if path.exists() or path.is_symlink():
                path.unlink()
        if archive is not None and archive.is_dir():
            for path in _db_file_set(database):
                if expected_snapshot[path.name] is None or intact[path.name]:
                    continue
                saved = archive / path.name
                if path == database:
                    rollback_tmp = database.with_name(f".rollback-{uuid4().hex}.sqlite")
                    try:
                        shutil.copy2(saved, rollback_tmp)
                        os.replace(rollback_tmp, database)
                    finally:
                        rollback_tmp.unlink(missing_ok=True)
                else:
                    shutil.copy2(saved, path)
        return _verify_file_set(database, expected_snapshot)
    except OSError:
        return False


def _raise_unresolved(database, all_entries, *, record_complete):
    verified_names = [e["name"] for e in all_entries if _verify_archive_entry(database, e)]
    if record_complete and all_entries and len(verified_names) == len(all_entries):
        raise _errors.make_error(
            RestoreUnresolvedError,
            "backup_restore_putback_failed",
            _mt.MT_TPL_BACKUP_004,
            archive="\n".join(verified_names),
        ) from None
    if verified_names:
        raise _errors.make_error(
            RestoreUnresolvedError,
            "backup_restore_putback_failed_partial",
            _mt.MT_TPL_BACKUP_005,
            archive="\n".join(verified_names),
        ) from None
    raise _errors.make_error(
        RestoreUnresolvedError,
        "backup_restore_putback_failed_no_archive",
        _mt.MT_BACKUP_UI_ERROR_005,
    ) from None


def restore_database(database, source):
    if source.resolve() == database.resolve():
        raise _errors.make_error(ValueError, "backup_restore_database_l74", _mt.MT_BACKUP_UI_ERROR_001)
    staging = database.with_name(f".restore-{uuid4().hex}.sqlite")
    archive = None
    marker_path = restore_marker_path(database)
    prior_marker_bytes = marker_path.read_bytes() if marker_path.is_file() else None
    prior_marker = read_restore_marker(database)
    prior_entries = list(prior_marker["entries"]) if prior_marker else []
    prior_incomplete = prior_marker is not None and not prior_marker["complete"]
    try:
        # Phase 1 (read-only on live set): verify source & staging, snapshot live set, create & verify complete archive.
        _verify_restore_file(source)
        with _isolated_copy_for_probe(source) as probe_source:
            with closing(sqlite3.connect(probe_source.resolve().as_uri() + "?mode=ro", uri=True)) as snapshot:
                backup_database(snapshot, staging)
        _verify_restore_file(staging)

        expected_snapshot = _snapshot_file_set(database)
        present = [path for path in _db_file_set(database) if path.exists()]
        archive_name = f"xuchuan-before-restore-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:6]}"
        if present:
            archive = _create_and_verify_archive(database, archive_name, expected_snapshot)

        # Phase 2 (before any live mutation): persist and unconditionally byte-verify cumulative restore marker.
        all_entries = list(prior_entries)
        if archive is not None:
            all_entries.append({"name": archive_name, "files": dict(expected_snapshot)})
        all_entries_verified = bool(all_entries) and not prior_incomplete and (prior_marker is None or prior_marker["valid"])
        _write_restore_marker(
            database,
            all_entries,
            archive_verified=all_entries_verified,
            prior_incomplete=prior_incomplete,
            prior_marker_bytes=prior_marker_bytes,
            new_archive=archive,
        )

        # Phase 3 (live mutation & post-replace verification): remove archived sidecars, replace main, verify.
        sidecars = [database.with_name(database.name + suffix) for suffix in DB_SIDECAR_SUFFIXES]
        try:
            for path in sidecars:
                if path.exists() or path.is_symlink():
                    path.unlink()
            os.replace(staging, database)
        except OSError as error:
            if _rollback_original_set(database, archive, expected_snapshot):
                _restore_or_clear_marker(database, prior_marker_bytes)
                raise error
            _raise_unresolved(database, all_entries, record_complete=not prior_incomplete)

        try:
            if any(path.exists() or path.is_symlink() for path in sidecars):
                raise ValueError("unexpected sidecar present after replacement")
            _verify_restore_file(database)
        except (OSError, sqlite3.Error, ValueError):
            if _rollback_original_set(database, archive, expected_snapshot):
                _restore_or_clear_marker(database, prior_marker_bytes)
                raise _errors.make_error(
                    ValueError, "backup_restore_reopen_failed", _mt.MT_BACKUP_UI_ERROR_003
                ) from None
            _raise_unresolved(database, all_entries, record_complete=not prior_incomplete)

        marker_path.unlink(missing_ok=True)
        return archive
    finally:
        staging.unlink(missing_ok=True)


def backup_database(connection, destination):
    """Publish a consistent, checked copy without touching the live file."""
    staging = destination.with_name(f".{destination.name}.{uuid4().hex}.tmp")
    try:
        with closing(sqlite3.connect(staging)) as target:
            connection.backup(target)
            validate_database(target)
        os.replace(staging, destination)
    finally:
        staging.unlink(missing_ok=True)


def backup_file_evidence(path):
    info = path.stat()
    if info.st_size <= 0:
        raise _errors.make_error(OSError, "backup_backup_file_evidence_l133", _mt.MT_BACKUP_UI_ERROR_002)
    return {
        _sv.SV_MODEL_CONTEXT_PROTOCOL_003: _sv.SV_BACKUP_METADATA_RECORD_005,
        _sv.SV_PROGRAM_RECORD_TEXT_002: path.name,
        _sv.SV_BACKUP_METADATA_RECORD_010: datetime.fromtimestamp(info.st_mtime).isoformat(
            sep=" ", timespec="seconds"
        ),
        _sv.SV_BACKUP_METADATA_RECORD_001: info.st_size,
    }


def latest_backup_evidence(directory, prefix="hour"):
    try:
        latest = max(directory.glob(f"{prefix}-*.sqlite"), default=None)
        if latest is None:
            return {_sv.SV_MODEL_CONTEXT_PROTOCOL_003: _sv.SV_BACKUP_METADATA_RECORD_004}
        return backup_file_evidence(latest)
    except OSError:
        return {_sv.SV_MODEL_CONTEXT_PROTOCOL_003: _sv.SV_BACKUP_METADATA_RECORD_011}


AUTO_SNAPSHOT_NAMES = (
    ("hour", r"hour-\d{4}-\d{2}-\d{2}_\d{2}\.sqlite", "hour-%Y-%m-%d_%H.sqlite"),
    ("day", r"day-\d{4}-\d{2}-\d{2}\.sqlite", "day-%Y-%m-%d.sqlite"),
)


def prune_automatic_backups(directory, now, hours, days):
    for (prefix, pattern, date_format), cutoff in zip(
        AUTO_SNAPSHOT_NAMES, (now - timedelta(hours=hours), now - timedelta(days=days))
    ):
        for path in directory.glob(f"{prefix}-*.sqlite"):
            if path.is_symlink() or not path.is_file() or not re.fullmatch(pattern, path.name):
                continue
            try:
                period_start = datetime.strptime(path.name, date_format)
            except ValueError:
                continue
            # Keep any period whose time window still overlaps the retention window.
            period = timedelta(hours=1) if prefix == "hour" else timedelta(days=1)
            if period_start + period <= cutoff:
                path.unlink(missing_ok=True)


def manual_backup(connection, directory, kind="manual"):
    directory.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    destination = directory / f"{kind}-{now:%Y%m%d-%H%M%S-%f}-{uuid4().hex[:6]}.sqlite"
    backup_database(connection, destination)
    return destination


def compact_database(connection, database, directory):
    reclaimed_pages = connection.execute("PRAGMA freelist_count").fetchone()[0]
    original_size = database.stat().st_size
    if not reclaimed_pages:
        return original_size, original_size, None
    safeguard = manual_backup(connection, directory, kind="before-vacuum")
    connection.execute("VACUUM")
    validate_database(connection)
    return original_size, database.stat().st_size, safeguard
