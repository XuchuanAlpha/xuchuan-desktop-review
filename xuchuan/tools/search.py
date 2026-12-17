"""Web search through the DeepSeek search endpoint."""
from datetime import datetime

from ..text_safety import redact_secrets
from ..shared import AttachmentError, SEARCH_URL
from ..outbound.transport import HTTP_ERRORS, NETWORK_ERRORS, request_api, split_url
from ..storage import stored_values as _sv
from ..agent import protocol_zh as _pz


SEARCH_SOURCE = _sv.SV_SEARCH_EVENT_RECORD_006


LANGUAGE_PATHS = {"zh-cn": _sv.SV_SEARCH_EVENT_RECORD_018, "zh-hans": _sv.SV_SEARCH_EVENT_RECORD_018, "sc": _sv.SV_SEARCH_EVENT_RECORD_018, "zh-tw": _sv.SV_SEARCH_EVENT_RECORD_019, "zh-hant": _sv.SV_SEARCH_EVENT_RECORD_019, "zh-hk": _sv.SV_SEARCH_EVENT_RECORD_019, "tc": _sv.SV_SEARCH_EVENT_RECORD_019}


def canonical_search_url(url):
    try:
        scheme, hostname, username, password, path, port, query_items = split_url(url)
        if scheme not in ("http", "https") or not hostname or username or password:
            return None
        parts = [part for part in path.split("/") if part]
        if any(a.lower() == b.lower() and a.lower().endswith((".aspx", ".html", ".php"))
               for a, b in zip(parts, parts[1:])):
            return None
        language = LANGUAGE_PATHS.get(parts[0].lower()) if parts else None
        if language:
            parts = parts[1:]
        query = []
        for key, value in query_items:
            if key.lower().startswith("utm_") or key.lower() in ("fbclid", "gclid"):
                continue
            if key.lower() in ("lang", "locale", "language") and value.lower() in LANGUAGE_PATHS:
                language = LANGUAGE_PATHS[value.lower()]
                continue
            query.append((key, value))
        host = hostname.lower()
        if port is not None and (scheme, port) not in (("http", 80), ("https", 443)):
            host = f"{host}:{port}"
        return (host, "/" + "/".join(parts), tuple(sorted(query, key=lambda item: item[0]))), language
    except ValueError:
        return None


def distinct_search_results(rows):
    found, aliases = {}, {}
    skipped = 0
    for row in rows[:8]:
        if not isinstance(row, dict):
            skipped += 1
            continue
        url = row.get("url")
        normalized = canonical_search_url(url) if isinstance(url, str) and len(url) <= 2000 else None
        if normalized is None:
            skipped += 1
            continue
        canonical, language = normalized
        # Only collapse locale paths whose host, remaining path and functional parameters match.
        if canonical not in found:
            found[canonical] = {_sv.SV_FLOW_SEARCH_RESULT_FIELD_002: " ".join(str(row.get("title") or url).split())[:400],
                                _sv.SV_FLOW_SEARCH_RESULT_FIELD_001: url, _pz.PZ_SEARCH_RESULT_PROTOCOL_001: str(row.get("summary") or row.get("snippet") or "")[:1500]}
            aliases[canonical] = {}
        if language:
            aliases[canonical].setdefault(language, url)
    for canonical, languages in aliases.items():
        if len(languages) > 1:
            found[canonical][_sv.SV_PROGRAM_STATUS_STORED_017] = languages
    return list(found.values()), skipped


def public_search(connection, key, search, *, turn_context=None, opener=None):
    query, source, confirmed, skip_reason, *confirmation = search
    if source != SEARCH_SOURCE or not confirmed:
        skip_reason = skip_reason or _sv.SV_SEARCH_EVENT_RECORD_020
    elif not query.strip():
        skip_reason = skip_reason or _sv.SV_SEARCH_EVENT_RECORD_007
    elif len(query) > 128:
        skip_reason = skip_reason or _sv.SV_SEARCH_EVENT_RECORD_008
    if redact_secrets(query, key) != query:
        query = "[REDACTED]"
        skip_reason = _sv.SV_SEARCH_EVENT_RECORD_001
    outcome = _sv.SV_SEARCH_EVENT_RECORD_021 if skip_reason else _sv.SV_SEARCH_EVENT_RECORD_017
    confirmed_at = confirmation[0] if confirmation and isinstance(confirmation[0], datetime) else datetime.now().astimezone()
    with connection:
        log_id = connection.execute("""
            INSERT INTO search_event (created_at, query, source, confirmed, outcome, detail)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (confirmed_at.isoformat(timespec="seconds"),
              query if source == SEARCH_SOURCE else "", source, int(confirmed), outcome, skip_reason)).lastrowid
    if skip_reason:
        return _sv.SV_TPL_SEARCH_052.format(skip_reason=skip_reason), []

    try:
        response = request_api(SEARCH_URL, {"query": query, "count": 8}, key, turn_context=turn_context, opener=opener)
        rows = response["results"]
        if not isinstance(rows, list):
            raise ValueError("Invalid search results")
        results, skipped = distinct_search_results(rows)
        merged = len(rows[:8]) - len(results) - skipped
        detail = _sv.SV_TPL_SEARCH_053.format(p1=len(rows), p3=len(results))
        if merged:
            detail += _sv.SV_TPL_SEARCH_054.format(merged=merged)
        if skipped:
            detail += _sv.SV_TPL_SEARCH_055.format(skipped=skipped)
        outcome = _sv.SV_FLOW_SEARCH_OUTCOME_002
    except AttachmentError:
        with connection:
            connection.execute("UPDATE search_event SET outcome=?, detail=? WHERE id=?",
                               (_sv.SV_SEARCH_EVENT_RECORD_015, _sv.SV_SEARCH_EVENT_RECORD_014, log_id))
        raise
    except HTTP_ERRORS as error:
        with error:
            outcome, detail, results = _sv.SV_FLOW_SEARCH_OUTCOME_001, f"HTTP {error.code}", []
    except (*NETWORK_ERRORS, OSError, ValueError, KeyError, TypeError):
        outcome, detail, results = _sv.SV_FLOW_SEARCH_OUTCOME_001, _sv.SV_SEARCH_EVENT_RECORD_004, []
    with connection:
        connection.execute("UPDATE search_event SET outcome = ?, detail = ? WHERE id = ?",
                           (outcome, detail, log_id))
    return (_sv.SV_TPL_SEARCH_056.format(outcome=outcome, detail=detail, query=query, confirmed_at=confirmed_at, p9=len(results))), results
