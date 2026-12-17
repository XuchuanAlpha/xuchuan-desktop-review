"""Names shared by the send path, the tools and the turn runner (layer 0)."""
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol


_ACTIVE_OUTBOUND = set()


def is_outbound_active(request_id):
    return request_id in _ACTIVE_OUTBOUND


def _mark_outbound_active(request_id):
    _ACTIVE_OUTBOUND.add(request_id)


def _clear_outbound_active(request_id):
    _ACTIVE_OUTBOUND.discard(request_id)


class Approver(Protocol):
    def approve_outbound(self, descriptor) -> bool: ...
    def approve_files(self, items) -> set: ...


class Opener(Protocol):
    def __call__(self, request, timeout): ...


class CallableApprover:
    """Adapter for callers passing outbound/file approval callables."""

    def __init__(self, outbound_fn, files_fn=None):
        self._outbound_fn = outbound_fn
        self._files_fn = files_fn

    def approve_outbound(self, descriptor):
        return self._outbound_fn(descriptor) is True

    def approve_files(self, items):
        if self._files_fn is None:
            return set()
        return self._files_fn(items)


@dataclass(frozen=True)
class TurnContext:
    connection: Any
    execution: Any
    report_state: dict = field(default_factory=dict)
    notify_integrity: Callable | None = None
    approver: Approver | None = None
    notify_audit: Callable[[str], None] | None = None
    opener: Opener | None = None


MAX_FILE_READ = 65_536


class AttachmentError(Exception):
    pass


LOCAL_TOOLS = [
    {"type": "function", "function": {
        "name": "list_agent_directory",
        "description": "List files and subdirectories inside the user-selected folder; use relative paths, paginate with offset.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "offset": {"type": "integer", "minimum": 0}
        }, "additionalProperties": False}
    }},
    {"type": "function", "function": {
        "name": "find_agent_files",
        "description": "Search names of files and directories under the user-selected folder by a case-insensitive substring.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "query": {"type": "string"},
            "offset": {"type": "integer", "minimum": 0}
        }, "required": ["query"], "additionalProperties": False}
    }},
    {"type": "function", "function": {
        "name": "read_agent_file",
        "description": "Read an approved byte range of a project file. With no length, request approval from offset through EOF and deliver the standard page. Non-text attachments require offset zero and no length. Databases, backups and secrets are metadata-only.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"},
                       "offset": {"type": "integer", "minimum": 0},
                       "length": {"type": "integer", "minimum": 1, "maximum": MAX_FILE_READ}},
                       "required": ["path"], "additionalProperties": False}
    }},
]


SEARCH_URL = "https://api.deepseek.com/v1/tools/search"
