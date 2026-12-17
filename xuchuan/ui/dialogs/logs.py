"""Desktop user-interface components."""

from datetime import datetime
from datetime import timedelta
from datetime import timezone
from pathlib import Path
from tkinter import filedialog
from tkinter import ttk
from xuchuan import config
from xuchuan.agent.context import format_folder_conflicts
from xuchuan.domain.outputs import list_output_failures
from xuchuan.domain.outputs import output_failure_detail
from xuchuan.domain.outputs import output_item_label
from xuchuan.domain.outputs import output_turn_counts
from xuchuan.domain.outputs import recent_output_reply_ids
from xuchuan.domain.security_log import audit_trail_page
from xuchuan.domain.security_log import file_security_decision_rows
from xuchuan.domain.security_log import recent_archive_warning_statuses
from xuchuan.domain.security_log import recent_guidance_candidates
from xuchuan.domain.security_log import recent_guidance_decisions
from xuchuan.domain.security_log import recent_guidance_events
from xuchuan.domain.security_log import recent_history_notice_statuses
from xuchuan.domain.security_log import recent_legacy_tool_statuses
from xuchuan.domain.security_log import recent_local_problems
from xuchuan.domain.security_log import recent_reference_file_events
from xuchuan.domain.security_log import recent_search_events
from xuchuan.domain.settings import limit_change_records, reasoning_change_records
from xuchuan.ui.strings_zh import UI_LIMIT_LABELS
from xuchuan.domain.submissions import REQUIREMENTS_WARNING_PREFIX
from xuchuan.domain.turns import REPLY_BASELINE
from xuchuan.domain.turns import verify_records_and_replies_snapshot
from xuchuan.shared import is_outbound_active
from xuchuan.ui.chat_view import display_local_record
from xuchuan.ui.widgets import DarkScrolledText
from xuchuan.ui.widgets import new_dialog
from xuchuan import audit_trail
import hashlib
import json
import sqlite3
from xuchuan.domain import submission_guidance as guidance
import tkinter as tk

class LogDialogsMixin:
    def show_file_log_raw(self, parent, rows):
        dialog = new_dialog(parent)
        dialog.title("文件日志 · 原始快照")
        dialog.geometry("800x500")
        body = DarkScrolledText(dialog, wrap="word")
        body.pack(fill="both", expand=True, padx=12, pady=10)
        seen = set()
        for row_id, _, path, phase, _, details in rows:
            data = json.loads(details)
            action = data.get("授权处理")
            body.insert("end", f"#{row_id} · {path} · {phase}" + (f" · {action}" if action else "") + "\n")
            for key in ("批准快照", "当前快照"):
                snapshot = data.get(key)
                if snapshot is None:
                    continue
                serialized = json.dumps(snapshot, sort_keys=True, ensure_ascii=False)
                fingerprint = hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:8]
                marker = (data.get("决定编号") or row_id, fingerprint)
                if marker in seen:
                    body.insert("end", f"{key}：快照同上（{fingerprint}）\n")
                else:
                    seen.add(marker)
                    body.insert("end", f"{key} · {fingerprint}：{serialized}\n")
            reference = data.get("历史批准")
            if data.get("审批步") is not None:
                body.insert("end", f"审批第 {data['审批步']} 步 · 点击时间 {data['确认时间']}\n")
            if data.get("所涉批准"):
                body.insert("end", "本次点击关联的批准：" + "、".join(data["所涉批准"]) + "\n")
            if data.get("批准范围") is not None or data.get("请求范围") is not None:
                body.insert("end", f"范围 {data.get('批准范围') or data['请求范围']} · 文件大小 {data.get('文件大小')} 字节 · 决定编号 {data.get('决定编号')}\n")
            if isinstance(reference, dict):
                body.insert("end", f"历史批准 #{reference['日志编号']} · 第 {reference['轮号']} 轮\n")
            body.insert("end", "\n")
        body.configure(state="disabled")

    def show_failed_outputs(self, parent):
        dialog = new_dialog(parent, "未受理提交 · 本机只读原文", "740x510")
        records = list_output_failures(self.connection)
        selector = ttk.Combobox(dialog, state="readonly",
                                values=[f"回复 #{reply_id} · {kind} · 记录 #{number}"
                                        for number, reply_id, kind in records])
        selector.pack(fill="x", padx=12, pady=(12, 0))
        body = DarkScrolledText(dialog, wrap="word", state="disabled")
        body.pack(fill="both", expand=True, padx=12, pady=10)

        def render(event=None):
            index = selector.current()
            if index < 0:
                display_local_record(body, "暂无未受理的提交。")
                return
            reason, original = output_failure_detail(self.connection, records[index][0])
            display_local_record(body, f"{reason}\n\n{original}")

        selector.bind("<<ComboboxSelected>>", render)
        if records:
            selector.current(0)
        render()

    def show_audit_trail(self, parent):
        dialog = new_dialog(parent, "外发与校验审计", "850x575")
        toolbar = ttk.Frame(dialog)
        toolbar.pack(fill="x", padx=14, pady=6)
        note = ("永久保留；默认显示最近 90 天，更早记录可在只读归档中查询。"
                "检查点请另存。核验会比对检查点覆盖的记录，并检查本地整条链；"
                "整库被替换或重算时，需使用事先保存在库外的检查点。"
                "检查点之后从未对外保存的尾部，无法凭旧检查点证明其完整性。")
        ttk.Label(dialog, text=note, wraplength=790).pack(fill="x", padx=14, pady=4)
        status = tk.StringVar(dialog)
        ttk.Label(dialog, textvariable=status, wraplength=790).pack(fill="x", padx=14, pady=4)
        text = DarkScrolledText(dialog, wrap="word", font=self.fonts["body"])
        text.pack(fill="both", expand=True, padx=14, pady=8)
        pages = [None]
        archived = tk.BooleanVar(dialog)
        boundary = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat(timespec="seconds")
        labels = {
            "outbound_pending": "发起", "outbound_approval": "已有外发确认",
            "outbound_result": "结果", "verification_admitted": "校验计数",
            "verification_refused": "达到校验上限，已拒绝",
            "reply_recorded": "回复已入库", "guidance_decision": "指引决定", REPLY_BASELINE: "对话旧记录基线",
            "guidance_judgment": "指引判断", "guidance_event": "指引事件",
            "guidance_candidate": "待审候选", "guidance_marker": "旧记录分界",
            "guidance_baseline": "指引旧记录基线",
        }
        operations = guidance.OPERATIONS
        results = {"replied": "已回复", "cancelled": "已取消", "timed_out": "已超时", "failed": "已失败"}

        def render():
            rows = audit_trail_page(self.connection, pages[-1], boundary, archived.get())
            text.configure(state="normal")
            text.delete("1.0", "end")
            if not rows:
                text.insert("end", "该范围暂无记录。")
            for number, when, kind, turn_id, request_id, raw, outcome in rows[:100]:
                try:
                    data = json.loads(raw)
                    if not isinstance(data, dict):
                        raise ValueError("Audit metadata is not an object")
                except ValueError:
                    text.insert("end", f"#{number} · 审计记录无法读取，请按检查点核验。\n\n")
                    continue
                line = f"#{number} · {when} · {labels.get(kind, kind)}\n  轮号 {turn_id}"
                if request_id:
                    line += f" · 请求 {request_id}"
                if kind == "outbound_pending":
                    ids = "、".join(f"#{value}" for value in data.get("file_approvals", []))
                    links = ([f"A11 文件审批日志 {ids}"] if ids else [])
                    if data.get("outbound_approval") is not None:
                        links.append(f"外发确认 #{data['outbound_approval']}")
                    if outcome:
                        try:
                            state = results[json.loads(outcome)["status"]]
                        except (ValueError, TypeError, KeyError):
                            state = "结果记录无法读取"
                    else:
                        state = "待结果" if is_outbound_active(request_id) else audit_trail.UNKNOWN
                    line += (f"\n  {data.get('endpoint', '?')} · {state} · "
                             + ("；".join(links) or "无单独审批记录")
                             + f"\n  SHA-256 {data.get('sha256', '?')}")
                elif kind == "outbound_result":
                    line += f" · {results.get(data.get('status'), '结果记录无法读取')}"
                    if data.get("response_sha256"):
                        line += f"\n  原始响应 SHA-256 {data['response_sha256']}"
                elif kind == "reply_recorded":
                    line += (f"\n  回复 #{data.get('reply_id', '?')}（提问 #{data.get('question_id', '?')}）"
                             f"\n  原始响应 SHA-256 {data.get('response_sha256') or '无（本轮无外发审计）'}"
                             f"\n  解析文本 SHA-256 {data.get('parsed_sha256') or '无'}"
                             f"\n  入库文本 SHA-256 {data.get('stored_sha256', '?')}"
                             f"\n  提问文本 SHA-256 {data.get('question_sha256') or '无（v35.5 r2 之前的记录）'}")
                    # Review fix (v35.5 r3): this count belongs to reply_recorded events, not to the baseline.
                    if data.get("lone_surrogates_replaced"):
                        line += f"\n  已替换孤立代理字符 {data['lone_surrogates_replaced']} 个"
                elif kind == REPLY_BASELINE:
                    line += (f" · 覆盖对话 {data.get('count', '?')} 条（编号至 #{data.get('max_id', '?')}）"
                             f"\n  基线 SHA-256 {data.get('sha256', '?')}")
                elif kind == "guidance_decision":
                    decision = {"approved": "批准", "rejected": "拒绝"}.get(data.get("decision"), "?")
                    answers = "、".join(data.get("answers") or []) or "无判断记录"
                    line += (f" · #{request_id} · {data.get('name', '?')} · {decision}"
                             f"\n  内容 SHA-256 {data.get('content_sha256', '?')} · 三问 {answers}"
                             f"\n  行哈希 {data.get('row_sha256', '?')}")
                elif kind == "guidance_candidate":
                    line += (f" · {data.get('name', '?')} · {operations.get(data.get('operation'), '?')}"
                             f" · 第 {data.get('count', '?')} 次\n  候选 SHA-256 {data.get('candidate_sha256', '?')}")
                elif kind == "guidance_baseline":
                    tables = data.get("tables", {})
                    line += " · " + "；".join(f"{name.removeprefix('submission_guidance_')} {item.get('count', '?')} 行"
                                              for name, item in tables.items())
                elif kind.startswith("guidance_"):
                    line += f" · #{request_id} · 行哈希 {data.get('row_sha256', '?')}"
                elif kind.startswith("verification_"):
                    line += f" · {data.get('used', '?')}/{data.get('limit', '?')}"
                text.insert("end", line + "\n\n")
            text.configure(state="disabled")
            older.state(["!disabled"] if len(rows) > 100 else ["disabled"])
            newer.state(["!disabled"] if len(pages) > 1 else ["disabled"])
            return rows[99][0] if len(rows) > 100 else None

        def navigate(direction):
            if direction == 0:
                pages[:] = [None]
            elif direction > 0:
                pages.append(next_page[0])
            else:
                pages.pop()
            next_page[0] = render()

        def export():
            try:
                line = audit_trail.export_checkpoint(self.connection, config.VERSION)
                path = filedialog.asksaveasfilename(parent=dialog, defaultextension=".txt",
                                                    initialfile=f"audit-checkpoint-v{config.VERSION}.txt")
                if path:
                    Path(path).write_bytes(line.encode("utf-8"))
                    status.set("检查点已保存。可将该文件另存或由你交给见证人。")
            except (ValueError, OSError, sqlite3.Error) as error:
                status.set(f"无法导出审计检查点：{error}")

        def listed(problems):
            return "；".join(problems[:5]) + (f"；另有 {len(problems) - 5} 处" if len(problems) > 5 else "")

        def guidance_record_status():
            # Review fix (v35.5 r3): both comparisons read one SQLite snapshot, so a record written by
            # the sending thread between two queries is not reported as a mismatch.
            guidance_problems, problems, covered, chained = verify_records_and_replies_snapshot(self.connection)
            # A102: the guidance tables are compared with their baseline and chain events.
            text = (" 指引记录与审计链一致。" if not guidance_problems
                    else f" 指引记录核对发现不一致：{listed(guidance_problems)}。")
            if problems:
                return text + f" 对话记录核对发现不一致：{listed(problems)}。"
            return text + f" 对话记录与审计链一致：基线覆盖 {covered} 条，之后 {chained} 条逐条核对。"

        def verify_local():
            try:
                count, _, _ = audit_trail.verify_chain(self.connection)
                status.set(f"本机审计链完整：共 {count} 条。" + guidance_record_status())
            except (ValueError, KeyError, TypeError, AttributeError, sqlite3.Error) as error:
                status.set(f"本机核验异常：{error}")

        def check():
            window = new_dialog(dialog, "按检查点核验", "690x205")
            ttk.Label(window, text="粘贴外部保存的完整检查点一行，保留制表符。").pack(anchor="w", padx=14)
            entry = DarkScrolledText(window, height=3, wrap="word", font=self.fonts["body"])
            self.pinyin.attach(entry)
            entry.pack(fill="x", padx=14, pady=6)

            def compare():
                try:
                    covered, current = audit_trail.compare_checkpoint(self.connection, entry.get("1.0", "end-1c"))
                    status.set(f"检查点通过：覆盖 {covered} 条；本机共有 {current} 条。"
                               + guidance_record_status())
                except (ValueError, KeyError, TypeError, AttributeError, sqlite3.Error) as error:
                    status.set(f"检查点异常：{error}")
                window.destroy()

            ttk.Button(window, text="核验", command=compare).pack(anchor="w", padx=14, pady=6)
            entry.focus_set()

        ttk.Button(toolbar, text="刷新", command=lambda: navigate(0)).pack(side="left")
        ttk.Checkbutton(toolbar, text="查看只读归档", variable=archived,
                        command=lambda: navigate(0)).pack(side="left", padx=5)
        newer = ttk.Button(toolbar, text="上一页", command=lambda: navigate(-1))
        newer.pack(side="left")
        older = ttk.Button(toolbar, text="下一页", command=lambda: navigate(1))
        older.pack(side="left")
        ttk.Button(toolbar, text="导出审计检查点", command=export).pack(side="left", padx=6)
        ttk.Button(toolbar, text="按检查点核验", command=check).pack(side="left")
        ttk.Button(toolbar, text="核验本机记录", command=verify_local).pack(side="left", padx=6)
        next_page = [render()]

    def show_program_log(self):
        dialog = new_dialog(self.root)
        dialog.title("程序日志 · 拦截与本机工具")
        dialog.geometry("740x510")
        ttk.Button(dialog, text="查看未受理原文", command=lambda: self.show_failed_outputs(dialog)).pack(
            side="top", anchor="w", padx=14, pady=(0, 6))
        text = DarkScrolledText(dialog, wrap="word", font=self.fonts["body"])
        text.pack(fill="both", expand=True, padx=14, pady=14)
        ttk.Button(dialog, text="外发与校验审计", command=lambda: self.show_audit_trail(dialog)).pack(
            side="top", anchor="w", padx=14, pady=(0, 6), before=text)
        problems = recent_local_problems(self.connection)
        text.insert("end", "本机程序异常记录\n")
        for when, detail in problems:
            text.insert("end", f"{when} · {detail}\n")
        if not problems:
            text.insert("end", "暂无本机异常记录。\n")
        text.insert("end", "\n推理强度修改记录\n")
        changes = reasoning_change_records(self.connection)
        if not changes:
            text.insert("end", "暂无本机修改记录。\n")
        for change in changes:
            text.insert("end", f"{change['time']} · {change['actor']} · "
                               f"{change['previous']} → {change['value']}\n")
        text.insert("end", "\n限额修改记录\n")
        limit_changes = limit_change_records(self.connection)
        if not limit_changes:
            text.insert("end", "暂无本机修改记录。\n")
        for change in limit_changes:
            label = UI_LIMIT_LABELS[change["name"]]
            text.insert("end", f"{change['time']} · {change['actor']} · {label}: "
                               f"{change['previous']} → {change['value']}\n")
        text.insert("end", "\n指定参考文件 · 发送与跳过\n")
        for when, path, phase, outcome, details in recent_reference_file_events(self.connection):
            entry = json.loads(details)
            masked = " · 发出正文已脱敏" if entry.get("已脱敏") else ""
            text.insert("end", f"{when} · {phase} · {outcome} · {path}\n"
                               f"  SHA-256 {entry.get('SHA-256', '')}{masked}\n")
        text.insert("end", "\n格式参考冲突\n")
        for filename, reason in format_folder_conflicts(config.DATABASE.parent).items():
            text.insert("end", f"{filename} · {reason} · 已跳过\n")
        text.insert("end", "\n提交指引与文件完整性\n")
        for when, round_id, kind, detail in recent_guidance_events(self.connection):
            text.insert("end", f"{when} · {round_id} · {kind}\n")
            for index in range(0, len(detail), 512):
                text.insert("end", detail[index:index + 512] + "\n")
        for record in recent_guidance_decisions(self.connection):
            number, name, checksum, decision, proposer, approver, summary, when = record[:8]
            opinion, answer, expression, memory, identity, confirmed = record[8:]
            # A104: rows written before the v35.5 boundary are marked, never rewritten.
            origin = guidance.decision_origin(self.connection, number, expression is not None)
            text.insert("end", f"{when} · #{number} · {name} · {decision} · {checksum}"
                        + (f" · 「{origin}」" if origin else "") + "\n"
                        f"提议 {proposer} · 审批 {approver} · {summary}\n")
            empty = "（空）" if expression is not None and not origin else None
            for label, value in (("续川DS 的意见或反对（原文）", opinion or empty or "未记录意见"),
                                 ("审批人答复", answer or empty or "未记录答复")):
                text.insert("end", label + "\n")
                for part in value.splitlines():
                    for index in range(0, len(part) or 1, 256):
                        text.insert("end", part[index:index + 256] + "\n")
            if expression is not None:
                text.insert("end", f"三问 · 表达 {expression} · 记忆 {memory} · 自我描述 {identity}"
                            + (" · 已再次确认批准" if confirmed else "") + "\n")
        text.insert("end", "\n待审候选记录（只追加）\n")
        for when, name, approved_hash, candidate_hash, operation, count in recent_guidance_candidates(self.connection):
            text.insert("end", f"{when} · {name} · {guidance.OPERATIONS.get(operation, operation)} · 第 {count} 次"
                               f"\n  候选 {candidate_hash} · 当时已批准版本 {approved_hash or '无'}\n")
        text.insert("end", "\n回合交付 · 程序记录与人工决定\n")
        recent_deliveries = recent_output_reply_ids(self.connection)
        for (reply_id,) in recent_deliveries:
            counts = output_turn_counts(self.connection, reply_id)
            text.insert("end", f"程序记录 · 回复 #{reply_id}：待决定 {counts['待人工决定']}，"
                               f"已批准 {counts['人工批准']}，已驳回 {counts['人工驳回']}，"
                               f"未受理 {len(counts['未受理'])}。\n")
            for kind, number, decision in counts["记录"]:
                text.insert("end", f"  {output_item_label(kind, number, counts)} · 人工决定或当前状态：{decision}\n")
            for kind, reason in counts["未受理"]:
                text.insert("end", f"  {kind} · 程序未受理：{reason}\n")
            if counts.get("异常"):
                text.insert("end", f"  回执异常 · {counts['异常']}\n")
        text.insert("end", "\n需求单归档警告\n")
        for reply_id, when, content in recent_archive_warning_statuses(self.connection, REQUIREMENTS_WARNING_PREFIX):
            for line in content.splitlines():
                if line.startswith(REQUIREMENTS_WARNING_PREFIX):
                    text.insert("end", f"{when} · 回复 #{reply_id} · {line}\n")
        text.insert("end", "\n联网查询日志 · 确认字段与实际请求\n")
        for when, query, source, confirmed, outcome, detail in recent_search_events(self.connection):
            text.insert("end", f"{when} · {source} · {'已确认' if confirmed else '未确认'} · {outcome} · {detail}\n"
                               f"查询原文 {query!r}\n")
        text.insert("end", "\n文件授权只在本轮有效。同一轮内，须匹配路径和打开文件句柄的元数据快照。"
                          "更早的批准只供诊断。\n\n")
        text.insert("end", "程序安全日志 · 文件决策摘要\n")
        file_rows = file_security_decision_rows(self.connection)
        decisions = {}
        for row in file_rows:
            data = json.loads(row[5])
            number = data.get("决定编号") or row[0]
            decisions.setdefault(number, []).append((row, data))
        devices, files = {}, {}
        for number, group in decisions.items():
            (_, when, path, _, _, _), data = group[0]
            text.insert("end", f"{when} · {path or '路径不可用'} · 决定 {number} · 第 {data.get('轮号', '旧版未记录')} 轮\n")
            parts = []
            for (row_id, _, _, phase, outcome, _), entry in reversed(group):
                action = entry.get("授权处理")
                summary = f"{phase} #{row_id} {outcome}" + (f" · {action}" if action else "")
                parts.append(summary)
            text.insert("end", "  " + " → ".join(parts) + "\n")
            snapshot = next((entry.get("批准快照") or entry.get("当前快照") for _, entry in group
                             if entry.get("批准快照") or entry.get("当前快照")), None)
            if snapshot:
                device = snapshot.get("设备")
                file_key = (device, snapshot.get("文件编号"))
                dcode = devices.setdefault(device, f"d{len(devices) + 1}")
                fcode = files.setdefault(file_key, f"f{len(files) + 1}")
                digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:8]
                text.insert("end", f"  {dcode}/{fcode} · {snapshot.get('字节')} 字节 · 快照 {digest}\n")
        ttk.Button(dialog, text="查看原始快照", command=lambda: self.show_file_log_raw(dialog, file_rows)).pack(pady=(0, 10))
        text.insert("end", "\n续川只收到增量摘要。完整记录与文件路径留在本机。\n\n近期对话选取记录\n")
        history_records = recent_history_notice_statuses(self.connection)
        if not history_records:
            text.insert("end", "暂无对话省略记录。\n")
        for number, when, content in history_records:
            for line in content.splitlines():
                if line.startswith("程序记录 · 近期对话："):
                    text.insert("end", f"{when} · 回复 #{number} · {line}\n")
        text.insert("end", "\n旧版拦截与工具明细\n")
        records = recent_legacy_tool_statuses(self.connection)
        for number, when, count, raw in records:
            text.insert("end", f"{when} · 回复 #{number}\n")
            try:
                data = json.loads(raw)
            except (ValueError, TypeError):
                data = {}
            if not isinstance(data, dict):
                data = {}
            interceptions = data.get("状态行拦截", [])
            for entry in interceptions:
                text.insert("end", f"第 {entry['行号']} 行 · {entry['规则']}\n{entry['原文']}\n")
            if count and not interceptions:
                text.insert("end", f"旧版拦截 {count} 条，旧版未保存原文。\n")
            for index, entry in enumerate(data.get("本机工具", []), 1):
                text.insert("end", f"本机 {index} · {entry['工具']} · {entry['结果']}\n")
            text.insert("end", "\n")
        if not records:
            text.insert("end", "暂无拦截或本机工具记录。")
        text.configure(state="disabled")
