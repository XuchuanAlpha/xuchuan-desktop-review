"""Desktop limits, reasoning effort, usage, retention and appearance settings."""
from datetime import datetime
import json
import os
import shutil
from uuid import uuid4

from ..storage.backup import backup_database, prune_automatic_backups
from .security_log import delivery_marker, mark_delivered
from .submissions import ARCHIVE_LIMITS_KEY, archive_byte_limits, valid_archive_limits
from ..limits import ADJUSTABLE_LIMITS, DESKTOP_LIMITS, LIMITS
from ..storage import stored_values as _sv
from .. import errors as _errors
from .. import message_templates_zh as _mt


DAILY_TOKEN_WARNING = LIMITS["daily_tokens"].default
LIMIT_SETTINGS_KEY = "desktop_limits_v33"
LIMIT_DEFAULTS = tuple(LIMITS[name].default for name in DESKTOP_LIMITS)
LIMIT_RANGES = tuple((LIMITS[name].minimum, LIMITS[name].maximum) for name in DESKTOP_LIMITS)
LIMIT_LOG_PREFIX = "desktop_limit_change:"


def desktop_limits(connection):
    try:
        values = json.loads(delivery_marker(connection, LIMIT_SETTINGS_KEY, "null"))
    except (ValueError, TypeError):
        return LIMIT_DEFAULTS
    if valid_desktop_limits(values):
        return tuple(values)
    return LIMIT_DEFAULTS


def valid_desktop_limits(values):
    return (isinstance(values, (tuple, list)) and len(values) == len(LIMIT_RANGES)
            and all(type(value) is int and low <= value <= high
                    for value, (low, high) in zip(values, LIMIT_RANGES)))


def save_desktop_limits(connection, values):
    if not valid_desktop_limits(values):
        raise ValueError("Invalid desktop limits")
    # Store local preferences as an additive key in the existing metadata table.
    mark_delivered(connection, LIMIT_SETTINGS_KEY, json.dumps(values))


REASONING_EFFORT_OPTIONS = ("none", "low", "high", "max")
DEFAULT_REASONING_EFFORT = "low"
REASONING_SETTING = "desktop_reasoning_effort"
REASONING_LOG_PREFIX = "desktop_reasoning_change:"


def requested_reasoning_effort(value):
    # Preserve callers of the old boolean interface.
    if type(value) is bool:
        return DEFAULT_REASONING_EFFORT if value else "none"
    if value not in REASONING_EFFORT_OPTIONS:
        raise ValueError("Unsupported reasoning effort")
    return value


def reasoning_preference(connection):
    row = delivery_marker(connection, REASONING_SETTING, "")
    if row:
        try:
            record = json.loads(row)
        except (TypeError, ValueError):
            record = None
        if (isinstance(record, dict) and record.get("value") in REASONING_EFFORT_OPTIONS
                and all(isinstance(record.get(name), str) for name in ("time", "actor"))):
            return record
    return {"value": DEFAULT_REASONING_EFFORT, "time": "", "actor": ""}


def change_reasoning_preference(connection, value):
    value = requested_reasoning_effort(value)
    previous = reasoning_preference(connection)["value"]
    if previous == value:
        return
    now = datetime.now().astimezone().isoformat(timespec="milliseconds")
    record = {"value": value, "previous": previous, "time": now, "actor": _sv.SV_SETTINGS_STORED_ACTOR_001}
    encoded = json.dumps(record, ensure_ascii=False)
    # Store the setting and its local log together using the existing local metadata table.
    with connection:
        connection.execute(
            "INSERT INTO delivery_marker VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
            (REASONING_SETTING, encoded))
        connection.execute("INSERT INTO delivery_marker VALUES (?, ?)",
                           (REASONING_LOG_PREFIX + uuid4().hex, encoded))


def reasoning_change_records(connection):
    rows = connection.execute(
        "SELECT value FROM delivery_marker WHERE name GLOB ? ORDER BY rowid DESC",
        (REASONING_LOG_PREFIX + "*",))
    return [json.loads(encoded) for (encoded,) in rows]


def reasoning_display(record):
    changed = f"{record['time']} · {record['actor']}" if record["time"] else _mt.MT_SETTINGS_UI_TEXT_010
    return _errors.make_message(
        "settings_reasoning_display",
        _mt.MT_TPL_SETTINGS_015,
        p1=record["value"],
        DEFAULT_REASONING_EFFORT=DEFAULT_REASONING_EFFORT,
        changed=changed,
    )


def daily_usage(connection, now=None):
    day = (now or datetime.now().astimezone()).date().isoformat()
    row = connection.execute("SELECT tokens FROM daily_usage WHERE day=?", (day,)).fetchone()
    return row[0] if row else 0


USAGE_SCOPE_NOTICE = _mt.MT_SETTINGS_UI_TEXT_001


def daily_usage_warning(used, limit):
    # Warn at 90% (rounded up) and at the configured threshold.
    if used >= limit:
        state = _mt.MT_SETTINGS_UI_TEXT_007
        code = "settings_daily_usage_warning_reached"
    elif used >= (9 * limit + 9) // 10:
        state = _mt.MT_SETTINGS_UI_TEXT_006
        code = "settings_daily_usage_warning_approaching"
    else:
        return ""
    return _errors.make_message(
        code,
        _mt.MT_TPL_SETTINGS_016 + USAGE_SCOPE_NOTICE,
        used=used,
        state=state,
        limit=limit,
    )


def record_usage(connection, usage):
    tokens = usage.get("total_tokens")
    if type(tokens) is not int or tokens < 0:
        tokens = sum(max(0, usage.get(k, 0)) for k in ("prompt_tokens", "completion_tokens")
                     if type(usage.get(k)) is int)
    with connection:
        connection.execute("""INSERT INTO daily_usage(day,tokens) VALUES (?,?)
            ON CONFLICT(day) DO UPDATE SET tokens=tokens+excluded.tokens""",
            (datetime.now().astimezone().date().isoformat(), tokens))


DEFAULT_RETENTION = (48, 28)


def backup_retention(connection):
    return connection.execute(
        "SELECT hours, days FROM backup_retention WHERE id = 1"
    ).fetchone() or DEFAULT_RETENTION


def store_retention(connection, hours, days):
    with connection:
        connection.execute("""
            INSERT INTO backup_retention (id, hours, days) VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET hours=excluded.hours, days=excluded.days
        """, (hours, days))


def save_appearance(connection, family, size):
    with connection:
        connection.execute("""
            INSERT INTO chat_appearance (id, family, size) VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET family=excluded.family, size=excluded.size
        """, (family, size))


def load_appearance(connection):
    return connection.execute("SELECT family, size FROM chat_appearance WHERE id=1").fetchone()


def save_limit_markers(connection, limits, archive_limits):
    """Save both preference keys and changes inside the caller's unit of work."""
    if not valid_desktop_limits(limits) or not valid_archive_limits(archive_limits):
        raise ValueError("Invalid limits")
    previous = (*desktop_limits(connection), *archive_byte_limits(connection))
    connection.executemany("""
                        INSERT INTO delivery_marker VALUES (?, ?)
                        ON CONFLICT(name) DO UPDATE SET value=excluded.value
                    """, ((LIMIT_SETTINGS_KEY, json.dumps(limits)),
                          (ARCHIVE_LIMITS_KEY, json.dumps(archive_limits))))
    when = datetime.now().astimezone().isoformat(timespec="milliseconds")
    connection.executemany(
        "INSERT INTO delivery_marker VALUES (?, ?)",
        ((LIMIT_LOG_PREFIX + uuid4().hex, json.dumps(
            {"name": name, "previous": old, "value": value, "time": when,
             "actor": _sv.SV_SETTINGS_STORED_ACTOR_001}, ensure_ascii=False))
         for name, old, value in zip(ADJUSTABLE_LIMITS, previous, (*limits, *archive_limits), strict=True)
         if old != value),
    )


def limit_change_records(connection):
    rows = connection.execute(
        "SELECT value FROM delivery_marker WHERE name GLOB ? ORDER BY rowid DESC",
        (LIMIT_LOG_PREFIX + "*",))
    return [json.loads(encoded) for (encoded,) in rows]


def snapshot_database(connection, directory, now=None):
    directory.mkdir(parents=True, exist_ok=True)
    now = now or datetime.now()
    latest = directory / f"hour-{now:%Y-%m-%d_%H}.sqlite"
    backup_database(connection, latest)
    daily = directory / f"day-{now:%Y-%m-%d}.sqlite"
    if not daily.exists():
        staging = directory / f".{uuid4().hex}.tmp"
        try:
            shutil.copyfile(latest, staging)
            os.replace(staging, daily)
        finally:
            staging.unlink(missing_ok=True)
    prune_automatic_backups(directory, now, *backup_retention(connection))
    return latest
