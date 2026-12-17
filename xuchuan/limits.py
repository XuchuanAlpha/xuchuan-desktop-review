"""Hard-coded behavior limits and the five editable desktop settings."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Limit:
    default: int
    minimum: int | None
    maximum: int | None
    unit: str
    description: str
    adjustable: bool = False


LIMITS = {
    "recent_count": Limit(24, 2, 200, "items", "Recent conversation message count", adjustable=True),
    "recent_chars": Limit(100000, 100, 250000, "chars", "Recent conversation character budget", adjustable=True),
    "daily_tokens": Limit(10000000, 1, 1000000000, "tokens", "Daily token warning threshold", adjustable=True),
    "requirements_bytes": Limit(8192, 1, None, "bytes", "Requirements submission UTF-8 byte limit", adjustable=True),
    "appendix_bytes": Limit(12288, 1, None, "bytes", "Appendix submission UTF-8 byte limit", adjustable=True),
    "daily_warning_percent": Limit(90, None, None, "percent", "Advance warning fraction of the daily threshold"),
    "memory_chars": Limit(12000, None, None, "chars", "Long-term memory body length"),
    "note_chars": Limit(300, None, None, "chars", "Note body length"),
    "submission_blocks_per_kind": Limit(1, None, None, "items", "Maximum submission blocks of each kind per reply"),
    "active_notes": Limit(8, None, None, "items", "Active notes included in a request"),
    "note_receipts": Limit(8, None, None, "items", "Recent note receipts included in a request"),
    "memory_requests": Limit(8, None, None, "items", "Recent memory request receipts"),
    "memory_operation_chars": Limit(40, None, None, "chars", "Retained memory operation text"),
    "memory_category_chars": Limit(120, None, None, "chars", "Retained memory category"),
    "memory_index_chars": Limit(40, None, None, "chars", "Retained memory index text"),
    "memory_reason_chars": Limit(1500, None, None, "chars", "Retained memory-request reason"),
    "response_tokens_without_reasoning": Limit(7200, None, None, "tokens", "Model request max_tokens without reasoning"),
    "response_tokens_with_reasoning": Limit(65536, None, None, "tokens", "Model request max_tokens with reasoning"),
    "tool_rounds": Limit(6, None, None, "rounds", "Maximum model-tool rounds"),
    "tool_calls_per_batch": Limit(12, None, None, "calls", "Maximum tool calls per batch"),
    "approval_timeout": Limit(180, None, None, "seconds", "Default approval timeout"),
    "request_timeout": Limit(115, None, None, "seconds", "Standard network request timeout"),
    "upload_timeout": Limit(650, None, None, "seconds", "Attachment upload timeout"),
    "response_bytes": Limit(16777216, None, None, "bytes", "Network response read ceiling"),
    "http_error_bytes": Limit(16384, None, None, "bytes", "HTTP error body read ceiling"),
    "http_error_chars": Limit(600, None, None, "chars", "Visible HTTP error text ceiling"),
    "image_attachment_mib": Limit(64, None, None, "MiB", "Maximum image attachment size"),
    "document_attachment_mib": Limit(100, None, None, "MiB", "Maximum document attachment size"),
    "data_attachment_mib": Limit(32, None, None, "MiB", "Maximum data attachment size"),
    "local_read_bytes": Limit(65536, 1, 65536, "bytes", "Explicit local file read length"),
    "local_offset_bytes": Limit(1000000000, 0, 1000000000, "bytes", "Maximum local file tool offset"),
    "local_default_read_bytes": Limit(16388, None, None, "bytes", "Standard local file excerpt page"),
    "local_text_probe_bytes": Limit(16384, None, None, "bytes", "Local file text inspection prefix"),
    "local_listing_items": Limit(60, None, None, "items", "Local directory entries per page"),
    "local_find_items": Limit(60, None, None, "items", "Local file search results per page"),
    "local_request_chars": Limit(96, None, None, "chars", "Retained local tool request identifier"),
    "local_path_excerpt_chars": Limit(240, None, None, "chars", "Diagnostic path excerpt"),
    "search_query_chars": Limit(128, None, None, "chars", "Public search query length"),
    "search_candidates": Limit(8, None, None, "items", "Public search result cap"),
    "search_url_chars": Limit(2000, None, None, "chars", "Public search result URL cap"),
    "search_title_chars": Limit(400, None, None, "chars", "Public search result title excerpt"),
    "search_summary_chars": Limit(1500, None, None, "chars", "Public search result summary excerpt"),
    "reference_file_bytes": Limit(131072, None, None, "bytes", "Reference file read ceiling"),
    "verification_calls": Limit(8, None, None, "calls", "Per-turn integrity tool usage cap"),
    "guidance_files": Limit(8, None, None, "items", "Per-turn guidance selection count"),
    "guidance_file_bytes": Limit(32768, None, None, "bytes", "Maximum single guidance file size"),
    "guidance_turn_bytes": Limit(65536, None, None, "bytes", "Maximum loaded guidance bytes per turn"),
    "guidance_rule_bytes": Limit(65536, 1, 65536, "bytes", "Maximum declared submission limit in guidance"),
    "guidance_proposer_chars": Limit(100, 1, 100, "chars", "Guidance proposer name length"),
    "guidance_approver_chars": Limit(100, 1, 100, "chars", "Guidance approver name length"),
    "guidance_summary_chars": Limit(500, 1, 500, "chars", "Guidance change description length"),
    "witness_file_bytes": Limit(131072, None, None, "bytes", "Witness file read ceiling"),
    "witness_source_chars": Limit(300, None, None, "chars", "Witness source reference length"),
    "witness_field_chars": Limit(160, None, None, "chars", "Witness metadata field length"),
    "verified_file_bytes": Limit(2000000, None, None, "bytes", "Integrity verification per file read ceiling"),
    "verification_args_chars": Limit(512, None, None, "chars", "Integrity tool argument length"),
    "summary_witness_items": Limit(8, None, None, "items", "Witness rows per integrity summary file"),
    "security_model_lines": Limit(8, None, None, "items", "File security context lines including omission notice"),
    "security_model_bytes": Limit(4096, None, None, "bytes", "File security context byte limit"),
    "security_name_cap": Limit(100, None, None, "chars", "Truncation threshold for event file names"),
    "security_name_excerpt": Limit(84, None, None, "chars", "Retained file name prefix in event text"),
    "security_request_chars": Limit(96, None, None, "chars", "Retained request identifier in event text"),
    "security_result_chars": Limit(330, None, None, "chars", "Retained event result"),
    "security_extra_chars": Limit(32, None, None, "chars", "Retained event supplemental text"),
    "problem_events": Limit(7, None, None, "items", "Recent file events in a local problem report"),
    "problem_step_chars": Limit(2000, None, None, "chars", "Replication steps in a local problem report"),
    "audit_page": Limit(100, None, None, "items", "Visible audit entries per page"),
    "audit_query_page": Limit(101, None, None, "items", "Audit query row limit including page sentinel"),
    "local_problems": Limit(100, None, None, "items", "Recent local problems shown in the log"),
    "guidance_events": Limit(40, None, None, "items", "Recent guidance events shown in the log"),
    "guidance_decisions": Limit(30, None, None, "items", "Recent guidance decisions shown in the log"),
    "guidance_candidates": Limit(30, None, None, "items", "Recent guidance candidates shown in the log"),
    "archive_warnings": Limit(100, None, None, "items", "Recent archive warnings shown in the log"),
    "references_log": Limit(80, None, None, "items", "Recent reference-file events shown in the log"),
    "history_notices_log": Limit(100, None, None, "items", "Recent history truncation notices"),
    "tool_diagnostics_log": Limit(100, None, None, "items", "Recent tool diagnostics"),
    "output_summary": Limit(30, None, None, "items", "Recent output-receipt summaries"),
    "audit_issue_sample": Limit(5, None, None, "items", "Audit discrepancies to show before the omission notice"),
    "chat_history_page": Limit(40, None, None, "items", "Chat history messages loaded per page"),
    "quote_preview_chars": Limit(100, None, None, "chars", "Quote preview length"),
    "attachment_preview_chars": Limit(175, None, None, "chars", "Attachment name preview length"),
    "backup_preview_items": Limit(80, None, None, "items", "Backup entries displayed in the overview"),
    "outbound_preview_chunk": Limit(4096, None, None, "chars", "Maximum characters inserted per preview chunk"),
}


DESKTOP_LIMITS = ("recent_count", "recent_chars", "daily_tokens")
ARCHIVE_LIMITS = ("requirements_bytes", "appendix_bytes")
ADJUSTABLE_LIMITS = DESKTOP_LIMITS + ARCHIVE_LIMITS
