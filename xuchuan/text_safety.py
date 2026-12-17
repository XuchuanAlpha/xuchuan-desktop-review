"""Hashing and secret redaction for stored and displayed text."""
import hashlib
import re


def text_sha256(text):
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


SECRET_CONTENT = re.compile(
    rb"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:sk-(?:proj-)?[A-Za-z0-9_-]{20,})"
    rb"|AIza[A-Za-z0-9_-]{20,}|(?:api[_ -]?key|password|access[_ -]?token|client[_ -]?secret)[\x22\x27]?"
    rb"\s*[:=]\s*[\x22\x27]?[A-Za-z0-9_./+\-]{12,}", re.IGNORECASE,
)


LONE_SURROGATE = re.compile("[\ud800-\udfff]")


def replace_lone_surrogates(text):
    """A77: a JSON-decoded reply can hold lone surrogates, which cannot be encoded as UTF-8."""
    return LONE_SURROGATE.subn("\ufffd", text)


def redact_secrets(text, key=""):
    value = str(text)
    if key:
        value = value.replace(key, "[REDACTED]")
    value = re.sub(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----.*?(?:-----END (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|$)",
                   "[REDACTED PRIVATE KEY]", value, flags=re.S)
    return SECRET_CONTENT.sub(b"[REDACTED]", value.encode("utf-8")).decode("utf-8")


def redact_data(value, key=""):
    if isinstance(value, str):
        return redact_secrets(value, key)
    if isinstance(value, dict):
        return {redact_secrets(k, key): redact_data(v, key) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [redact_data(v, key) for v in value]
    return value
