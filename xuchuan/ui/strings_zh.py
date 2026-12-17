"""Layer-4 UI-only Chinese strings for the entry file and UI raises (no imports from xuchuan)."""

UI_FLOW_APP_WINDOW_TITLE_001 = '续川'
UI_DESKTOP_STARTUP_UI_001 = '无法访问数据目录。请检查磁盘是否可用、目录是否有写入权限。\n{error}'
UI_DESKTOP_STARTUP_UI_002 = '主数据库缺失，检测到已有备份。'
UI_DESKTOP_STARTUP_UI_003 = '需求单文件同步失败，数据库中的归档仍可在「需求单」查看。'
UI_DESKTOP_STARTUP_UI_004 = '恢复失败'
UI_DESKTOP_STARTUP_UI_005 = '恢复完成'
UI_DESKTOP_STARTUP_UI_006 = '{error}\n可以选择已知可用的备份恢复。'
UI_DESKTOP_STARTUP_UI_007 = '续川已经在运行，请切回原来的窗口。'
UI_DESKTOP_STARTUP_UI_008 = '聊天和记忆已恢复。'
UI_DESKTOP_STARTUP_UI_009 = '无法访问数据库。请检查磁盘和目录权限。\n{error}'
UI_DESKTOP_STARTUP_UI_010 = '无法使用所选备份。\n{error}'
UI_DESKTOP_STARTUP_UI_011 = '\n恢复前的数据保存在：\n{archive}'
UI_DESKTOP_STARTUP_UI_012 = '主数据库是空文件，检测到已有备份。'
UI_DESKTOP_STARTUP_UI_013 = '主数据库是空文件。'
UI_DESKTOP_STARTUP_UI_014 = '主数据库不包含数据表，已暂停自动初始化。'
UI_DESKTOP_STARTUP_UI_015 = '主数据库的数据库版本（{found}）高于当前程序支持的版本（{current}），已暂停自动初始化。'
UI_DESKTOP_STARTUP_UI_016 = '主数据库缺失，数据文件夹里有曾使用过的痕迹，已暂停自动初始化。'
UI_DESKTOP_STARTUP_UI_017 = '主数据库结构不完整或不是可识别的续川数据库，已暂停自动初始化。'
UI_DESKTOP_STARTUP_UI_018 = '检测到上一次恢复未完成，已暂停正常启动和自动备份。\n恢复前的数据保存在：\n{archive}\n请确认数据状态，或选择已知可用的备份完成恢复。'
UI_DESKTOP_STARTUP_UI_019 = '检测到未完成的恢复保护标记，但标记文件损坏或无法读取，已暂停正常启动和自动备份。\n请勿覆盖备份，先检查数据文件夹中的 xuchuan-before-restore-* 目录，或选择已知可用的备份完成恢复。'
UI_CHAT_VIEW_INVALID_DIR = '请选择普通资料目录。'
UI_CHAT_VIEW_ATTACHMENT_SIZE = '{name} 为空或超过 {limit} MiB。'
UI_BACKUP_EXPORT_OVERWRITE = '请选择另一个文件名，避免覆盖正在使用的数据库。'
UI_BACKUP_RESTORE_COUNT = '该备份包含 {count} 条对话记录。'
UI_BACKUP_RESTORE_COUNT_EMPTY = '警告：该备份包含 0 条对话记录。'
UI_BACKUP_RESTORE_COUNT_UNKNOWN = '无法预先读取该备份的对话条数。'


UI_LIMIT_LABELS = {
    "recent_count": "近期对话条数",
    "recent_chars": "近期对话总字符预算",
    "daily_tokens": "每日 token 提醒阈值",
    "requirements_bytes": "需求单上限",
    "appendix_bytes": "附录上限",
    "daily_warning_percent": "提前用量提醒比例",
    "memory_chars": "记忆正文上限",
    "note_chars": "笔记正文上限",
    "submission_blocks_per_kind": "每类提交块上限",
    "active_notes": "活动笔记条数",
    "note_receipts": "笔记回执条数",
    "memory_requests": "记忆申请回执条数",
    "memory_operation_chars": "记忆操作名长度",
    "memory_category_chars": "记忆分类长度",
    "memory_index_chars": "记忆编号长度",
    "memory_reason_chars": "记忆申请理由长度",
    "response_tokens_without_reasoning": "关闭推理时回复 token 上限",
    "response_tokens_with_reasoning": "启用推理时回复 token 上限",
    "tool_rounds": "工具轮数上限",
    "tool_calls_per_batch": "单批工具调用上限",
    "approval_timeout": "审批等待时间",
    "request_timeout": "常规请求超时",
    "upload_timeout": "附件上传超时",
    "response_bytes": "网络响应读取上限",
    "http_error_bytes": "HTTP 错误正文读取上限",
    "http_error_chars": "HTTP 错误文本上限",
    "image_attachment_mib": "图片附件上限",
    "document_attachment_mib": "文档附件上限",
    "data_attachment_mib": "数据附件上限",
    "local_read_bytes": "本机文件单次读取长度",
    "local_offset_bytes": "本机文件读取偏移上限",
    "local_default_read_bytes": "本机文件默认读取页",
    "local_text_probe_bytes": "本机文本探头长度",
    "local_listing_items": "本机目录单页条数",
    "local_find_items": "本机文件搜索单页条数",
    "local_request_chars": "本机工具请求编号长度",
    "local_path_excerpt_chars": "路径诊断摘录长度",
    "search_query_chars": "搜索查询长度",
    "search_candidates": "搜索候选结果条数",
    "search_url_chars": "搜索结果网址长度",
    "search_title_chars": "搜索结果标题长度",
    "search_summary_chars": "搜索结果摘要长度",
    "reference_file_bytes": "参考文件读取上限",
    "verification_calls": "完整性校验次数",
    "guidance_files": "每轮已选指引份数",
    "guidance_file_bytes": "单份指引大小",
    "guidance_turn_bytes": "单轮指引总大小",
    "guidance_rule_bytes": "指引声明字节上限",
    "guidance_proposer_chars": "指引提议者名称长度",
    "guidance_approver_chars": "指引审批人名称长度",
    "guidance_summary_chars": "指引变更摘要长度",
    "witness_file_bytes": "见证文件读取上限",
    "witness_source_chars": "见证来源名称长度",
    "witness_field_chars": "见证信息字段长度",
    "verified_file_bytes": "单个受校验文件读取上限",
    "verification_args_chars": "校验工具参数长度",
    "summary_witness_items": "每个文件摘要所列见证",
    "security_model_lines": "安全事件注入行数",
    "security_model_bytes": "安全事件注入字节数",
    "security_name_cap": "安全事件文件名截取阈值",
    "security_name_excerpt": "安全事件文件名前缀长度",
    "security_request_chars": "安全事件请求编号长度",
    "security_result_chars": "安全事件结果长度",
    "security_extra_chars": "安全事件附加文本长度",
    "problem_events": "问题报告最近文件事件条数",
    "problem_step_chars": "问题报告复现步骤长度",
    "audit_page": "审计单页记录条数",
    "audit_query_page": "审计单页查询条数（含续页探测）",
    "local_problems": "本地异常日志条数",
    "guidance_events": "指引事件日志条数",
    "guidance_decisions": "指引决策日志条数",
    "guidance_candidates": "指引候选日志条数",
    "archive_warnings": "归档告警日志条数",
    "references_log": "参考文件日志条数",
    "history_notices_log": "会话截取日志条数",
    "tool_diagnostics_log": "工具诊断日志条数",
    "output_summary": "交付汇总条数",
    "audit_issue_sample": "审计异常摘要条数",
    "chat_history_page": "聊天历史单页条数",
    "quote_preview_chars": "引用预览字符数",
    "attachment_preview_chars": "附件名预览字符数",
    "backup_preview_items": "备份清单预览条数",
    "outbound_preview_chunk": "外发预览每批渲染长度",
}
UI_LIMIT_UNITS = {
    "items": "条",
    "chars": "字符",
    "tokens": "token",
    "bytes": "字节",
    "percent": "%",
    "rounds": "轮",
    "calls": "次",
    "seconds": "秒",
    "MiB": "MiB",
}
