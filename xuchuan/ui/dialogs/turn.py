"""Desktop user-interface components."""

from datetime import datetime
from tkinter import ttk
from uuid import uuid4
from xuchuan import config
from xuchuan.agent.context import redact_inline_quotes
from xuchuan.agent.turn_runner import request_reply
from xuchuan.domain.memory import memory_receipts
from xuchuan.domain.notes import pending_note_id_for_reply
from xuchuan.domain.outputs import output_turn_counts
from xuchuan.domain.program_record import program_question_kind
from xuchuan.domain.program_record import program_record_for_question
from xuchuan.domain.security_log import problem_report
from xuchuan.domain.security_log import record_local_problem
from xuchuan.domain.settings import daily_usage
from xuchuan.domain.settings import daily_usage_warning
from xuchuan.domain.settings import desktop_limits
from xuchuan.domain.turns import TurnResult
from xuchuan.domain.turns import record_problem_event
from xuchuan.domain.turns import reply_program_status_content
from xuchuan.domain.turns import save_task
from xuchuan.domain.turns import save_turn
from xuchuan.outbound.transport import outbound_sections
from xuchuan.storage.db import unit_of_work
from xuchuan.text_safety import redact_secrets
from xuchuan.tools.local_files import guarded_input
from xuchuan.tools.search import SEARCH_SOURCE
from xuchuan.ui.chat_view import merge_draft_quotes
from xuchuan.ui.chat_view import saved_question
from xuchuan.ui.widgets import DarkScrolledText
from xuchuan.ui.widgets import messagebox
from xuchuan.ui.widgets import new_dialog
import queue
import sqlite3
import threading
import time

class TurnApproval:
    """Own one window and discard each request's controls before the next stage."""
    def __init__(self, root):
        self.root = root
        self.window = None
        self.waiting = None
        self.cancelled = False
        self.close_page = None
        self.step = 0

    def open(self, title):
        if self.window is None:
            self.window = new_dialog(self.root, geometry="800x620")
            self.window.protocol("WM_DELETE_WINDOW", self.cancel)
        if self.waiting is not None:
            self.waiting.destroy()
            self.waiting = None
        self.step += 1
        self.window.title(f"本轮审批 · 第 {self.step} 步 · {title}")
        page = ttk.Frame(self.window)
        page.pack(fill="both", expand=True)
        return self.window, page

    def cancel(self):
        self.cancelled = True
        if self.close_page is not None:
            self.close_page()
        self.finish()

    def between_steps(self):
        if self.window is not None and not self.cancelled:
            self.window.grab_release()
            self.window.title("本轮审批 · 等待下一步")
            self.waiting = ttk.Frame(self.window, padding=16)
            self.waiting.pack(fill="x")
            ttk.Label(self.waiting, text="正在处理本轮请求。若有新的审批，会显示在此窗口。").pack(anchor="w")
            ttk.Button(self.waiting, text="取消后续审批", command=self.cancel).pack(anchor="w", pady=(8, 0))

    def finish(self):
        if self.window is not None:
            self.window.destroy()
            self.window = None
            self.waiting = None

def empty_reply_status(finish_reason, reasoning):
    if finish_reason == "length":
        suffix = "可取消勾选「开启思考」再试。" if reasoning else "可缩短消息后再试。"
        return "DeepSeek 达到输出上限，未生成正文。" + suffix
    if finish_reason == "content_filter":
        return "DeepSeek 返回内容过滤状态，未生成正文。"
    if reasoning:
        return "DeepSeek 只返回思考内容，未生成正文。"
    return "DeepSeek 返回了空正文。"

class TurnMixin:
    def update_progress(self):
        progress = self.progress.get().strip()
        try:
            with unit_of_work(self.connection):
                save_task(self.connection, progress)
        except sqlite3.Error:
            self.status.set("进度保存失败，请重试。")
        else:
            self.schedule_backup()
            self.status.set("任务进度已保存。")

    def send_shortcut(self, event):
        self.send()
        return "break"

    def choose_secret_action(self):
        dialog = new_dialog(self.root)
        dialog.title("消息可能包含密钥")
        dialog.transient(self.root)
        result = ["cancel"]
        ttk.Label(dialog, text="检测到可能的密钥。请选择处理方式：", padding=14).pack()
        actions = ttk.Frame(dialog, padding=10)
        actions.pack()
        def finish(value):
            result[0] = value
            dialog.destroy()
        for label, value in (("取消", "cancel"), ("遮盖后发送", "masked"), ("仍然发送…", "raw")):
            ttk.Button(actions, text=label, command=lambda v=value: finish(v)).pack(side="left", padx=5)
        dialog.bind("<Escape>", lambda event: finish("cancel"))
        dialog.grab_set()
        self.root.wait_window(dialog)
        return result[0]

    def confirm_outbound(self, descriptor):
        started = time.perf_counter()
        turn = getattr(self, "turn_approval", None)
        if turn is None:
            window = dialog = new_dialog(self.root, "确认本次发送内容", "800x620")
        else:
            window, dialog = turn.open("确认本次发送内容")
        allowed = [False]
        scope = (descriptor['endpoint'], descriptor['model'])
        approved = self.outbound_approved.get(scope, set())
        sections = outbound_sections(descriptor, approved)
        if descriptor.get("guidance_state"):
            sections.insert(0, (False, "本轮提交指引 · " + descriptor["guidance_state"] + "\n\n"))
        sections.append((True, ("完整请求预览", lambda: "\n\n".join(
            [descriptor["metadata_text"], descriptor.get("tool_text", "")] +
            [f"消息块 {block['index'] + 1}\n{block['text']}" for block in descriptor["blocks"]]
        ))))
        ttk.Label(dialog, text=f"模型 / 服务：{descriptor['model']}\n地址：{descriptor['endpoint']}\n"
                  f"请求大小：{descriptor['size_bytes']:,} bytes\nSHA-256：{descriptor['sha256']}\n"
                  "仅批准本次完整请求；折叠内容仍会发送，可逐项展开查看。\n"
                  "预览中的密钥已遮盖；选择仍然发送时，原文只用于本次请求。",
                  wraplength=750, padding=10).pack(fill="x")
        body = DarkScrolledText(dialog, wrap="word")
        body.pack(fill="both", expand=True, padx=10)
        body.configure(state="disabled")
        progress = ttk.Label(dialog, text="正在加载新增内容…", padding=6)
        progress.pack(fill="x")
        buttons = ttk.Frame(dialog, padding=10)
        buttons.pack(fill="x")
        loading = [True]
        if descriptor.get("guidance_state"):
            ttk.Button(buttons, text="管理提交指引（下一轮生效）",
                       command=lambda: self.manage_guidance(window)).pack(side="left")
        pending = [None]
        def close():
            if pending[0] is not None:
                dialog.after_cancel(pending[0])
            dialog.destroy()
        if turn is not None:
            turn.close_page = close
        def approve():
            if loading[0]:
                return
            allowed[0] = True
            # Cache the latest approved request only, never an unbounded archive.
            self.outbound_approved[scope] = {(block['index'], block['sha256'])
                                             for block in descriptor['blocks']}
            close()
        approve_button = ttk.Button(buttons, text="批准本次发送", command=approve, state="disabled")
        approve_button.pack(side="left", padx=6)
        ttk.Button(buttons, text="取消", command=close).pack(side="left", padx=6)
        # Unchanged ranges are inserted lazily and can then be elided with tags.
        tag_counter = [0]
        def insert_chunks(content, done):
            chunks = iter(content[i:i + 4096] for i in range(0, len(content), 4096))
            def step():
                pending[0] = None
                if not dialog.winfo_exists():
                    return
                chunk = next(chunks, None)
                if chunk is None:
                    done()
                    return
                body.configure(state="normal")
                body.insert("end", chunk)
                body.configure(state="disabled")
                pending[0] = dialog.after(1, step)
            step()
        def append_section(index=0):
            if index == len(sections):
                loading[0] = False
                approve_button.state(["!disabled"])
                window.preview_metrics['loaded_ms'] = (time.perf_counter() - started) * 1000
                progress.configure(text="新增内容已加载；折叠内容可按需展开。")
                return
            collapsed, content = sections[index]
            if not collapsed:
                insert_chunks(content, lambda: append_section(index + 1))
                return
            summary, hidden = content
            tag_counter[0] += 1
            tag = f"approved_{tag_counter[0]}"
            details = {"inserted": False, "expanded": False, "busy": False}
            body.configure(state="normal")
            toggle = ttk.Button(body, text=summary + " · 展开")
            body.window_create("end", window=toggle)
            body.insert("end", "\n")
            mark = tag + "_start"
            body.mark_set(mark, "end-1c")
            body.mark_gravity(mark, "left")
            body.insert("end", "\n")
            body.configure(state="disabled")
            def expand():
                if details['busy'] or loading[0]:
                    return
                if details['inserted']:
                    details['expanded'] = not details['expanded']
                    body.tag_configure(tag, elide=not details['expanded'])
                    toggle.configure(text=summary + (" · 收起" if details['expanded'] else " · 展开"))
                    return
                details['busy'] = True
                loading[0] = True
                approve_button.state(["disabled"])
                full_text = hidden() if callable(hidden) else hidden
                parts = iter(full_text[i:i + 4096] for i in range(0, len(full_text), 4096))
                def expand_step():
                    pending[0] = None
                    part = next(parts, None)
                    if part is None:
                        details.update(inserted=True, expanded=True, busy=False)
                        loading[0] = False
                        approve_button.state(["!disabled"])
                        toggle.configure(text=summary + " · 收起")
                        return
                    body.configure(state="normal")
                    # Advance the insertion mark explicitly; surrounding text stays outside the tag.
                    body.mark_gravity(mark, "right")
                    body.insert(mark, part, (tag,))
                    body.mark_gravity(mark, "left")
                    body.configure(state="disabled")
                    pending[0] = dialog.after(1, expand_step)
                expand_step()
            toggle.configure(command=expand)
            append_section(index + 1)
        window.preview_metrics = {"mapped_ms": None, "loaded_ms": None}
        def mapped(event):
            if event.widget is dialog and window.preview_metrics['mapped_ms'] is None:
                window.preview_metrics['mapped_ms'] = (time.perf_counter() - started) * 1000
        dialog.bind("<Map>", mapped)
        escape = window.bind("<Escape>", lambda event: close())
        if turn is None:
            window.protocol("WM_DELETE_WINDOW", close)
        pending[0] = dialog.after(1, append_section)
        window.grab_set()
        self.root.wait_window(dialog)
        if turn is not None:
            turn.close_page = None
            if turn.window is not None:
                window.unbind("<Escape>", escape)
                if allowed[0]:
                    turn.between_steps()
                else:
                    turn.cancel()
        return allowed[0]

    def report_problem(self):
        dialog = new_dialog(self.root)
        dialog.title("报告问题 · 仅本地预览")
        dialog.geometry("760x540")
        ttk.Label(dialog, text="填写复现步骤后生成预览。不会自动发送；复制后请再次核对。", padding=10).pack()
        steps = DarkScrolledText(dialog, height=4, wrap="word")
        self.pinyin.attach(steps)
        steps.pack(fill="x", padx=10)
        body = DarkScrolledText(dialog, wrap="word")
        body.pack(fill="both", expand=True, padx=10, pady=8)
        def preview():
            report = problem_report(self.connection, steps.get("1.0", "end-1c"), self.key.get().strip())
            body.configure(state="normal")
            body.delete("1.0", "end")
            body.insert("1.0", report)
            body.configure(state="disabled")
        def copy():
            if messagebox.askyesno("复制报告", "已检查预览内容并同意复制到剪贴板？", parent=dialog):
                self.root.clipboard_clear()
                self.root.clipboard_append(body.get("1.0", "end-1c"))
        buttons = ttk.Frame(dialog, padding=10)
        buttons.pack()
        ttk.Button(buttons, text="生成 / 更新预览", command=preview).pack(side="left", padx=6)
        ttk.Button(buttons, text="确认后复制", command=copy).pack(side="left", padx=6)
        ttk.Button(buttons, text="关闭", command=dialog.destroy).pack(side="left", padx=6)
        preview()

    def send(self):
        if self.send_button.instate(["disabled"]):
            return
        query = self.search_entry.get() if self.web_lookup.get() else ""
        draft = self.compose.get("1.0", "end-1c")
        quotes = self.draft_quote_positions()
        question = merge_draft_quotes(draft, quotes)
        if not question:
            if self.attachments:
                question = "请分析我附上的文件。"
            elif query.strip():
                question = "请根据这次的公开搜索结果回答。"
            else:
                return
        key = self.key.get().strip()
        question = redact_inline_quotes(question, key)
        guarded = guarded_input(question, key, self.choose_secret_action,
                                lambda: messagebox.askyesno("再次确认", "仍要将原文中的密钥发送到模型？本地记录会脱敏。", parent=self.root))
        if guarded is None:
            self.status.set("已取消发送。")
            return
        question, stored_question = guarded
        if redact_secrets(query, key) != query:
            messagebox.showinfo("搜索词含密钥", "搜索词不会原样联网，请删除或遮盖后重试。", parent=self.root)
            return
        direct = program_question_kind(question) if not self.attachments and not quotes and not self.web_lookup.get() else None
        if direct:
            try:
                record = program_record_for_question(self.connection, direct)
            except (OSError, sqlite3.Error) as error:
                self.status.set(f"无法读取程序记录：{error}")
                return
            spoken = ("暂无可核对的程序记录。" if "没有可供核对" in record
                      else "请查看程序记录。")
            self.results.put(("reply", TurnResult(
                reply=spoken,
                usage={},
                finish_reason="stop",
                note=None,
                reasoning="",
                proposal=None,
                program_status=record,
                blocked=0,
            )))
            self.poll_reply(stored_question, True)
            return
        key = self.key.get().strip()
        if not key:
            self.settings.grid()
            self.status.set("请先在设置中粘贴 DeepSeek API key。")
            self.key.focus_set()
            return
        search = None
        if self.web_lookup.get():
            skip_reason = ""
            if not query.strip():
                skip_reason = "公开搜索词为空"
            elif not draft.strip() and (quotes or self.attachments):
                skip_reason = "消息只有引用或附件"
            search = (query, SEARCH_SOURCE, bool(query.strip()), skip_reason, datetime.now().astimezone())
        directory = self.material_directory if self.local_access.get() else None
        if self.local_access.get() and (directory is None or not directory.is_dir()):
            self.status.set("请先点「选择资料目录」，或取消勾选「检索本机资料」。")
            return
        # Raw send is transient; poll_reply receives only the masked representation.
        quote = redact_secrets(self.quote, key)
        _, _, threshold = desktop_limits(self.connection)
        warning = daily_usage_warning(daily_usage(self.connection), threshold)
        if warning and not messagebox.askyesno("今日用量提醒", warning, parent=self.root):
            return
        self.send_button.state(["disabled"])
        self.compose.configure(state="disabled")
        self.turn_approval = TurnApproval(self.root)
        self.audit_notice.set("")
        self.status.set("正在上传附件并分析。" if self.attachments else "正在等待 DeepSeek 回复。")
        threading.Thread(
            target=request_reply,
            args=(config.DATABASE, self.results, key, question, self.reasoning_effort.get(),
                  search, quote, self.attachments, directory,
                  tuple(self.guidance_names) if self.guidance_enabled.get() else None,
                  self.integrity_report_state),
            daemon=True,
        ).start()
        self.guidance_enabled.set(False)
        self.root.after(100, self.poll_reply, redact_secrets(saved_question(stored_question, quote, self.attachments), key))

    def poll_reply(self, question, open_record=False):
        try:
            kind, result = self.results.get_nowait()
        except queue.Empty:
            self.root.after(100, self.poll_reply, question, open_record)
            return

        if kind == "audit_notice":
            previous = self.audit_notice.get()
            self.audit_notice.set(f"{previous}\n{result}" if previous else result)
            self.root.after(0, self.poll_reply, question, open_record)
            return
        if kind == "integrity":
            self.show_integrity_notice(result)
            self.root.after(0, self.poll_reply, question, open_record)
            return
        turn = getattr(self, "turn_approval", None)
        if kind in ("outbound_approval", "file_approval"):
            content, decision, deadline = result
            outbound = kind == "outbound_approval"
            denied = False if outbound else set()
            approved = denied
            remaining_ms = int((deadline - time.monotonic()) * 1000)
            if turn is not None and not turn.cancelled and remaining_ms > 0:
                expiry = self.root.after(remaining_ms, turn.cancel)
                try:
                    approve = self.confirm_outbound if outbound else self.choose_file_batch
                    approved = approve(content)
                finally:
                    self.root.after_cancel(expiry)
            decision.put_nowait(approved if time.monotonic() < deadline else denied)
            self.root.after(100, self.poll_reply, question, open_record)
            return

        if turn is not None:
            turn.finish()
            self.turn_approval = None
        self.send_button.state(["!disabled"])
        self.compose.configure(state="normal")
        if kind == "worker_error":
            number, name, location = result
            message = f"后台任务异常，操作已结束。记录编号 {number} · {name} · {location}。"
            try:
                record_local_problem(self.connection, "background_worker_failed", message)
            except (sqlite3.Error, OSError):
                message += " 本机程序日志写入失败。"
            self.status.set(message)
            return
        if kind == "error":
            try:
                with unit_of_work(self.connection):
                    record_problem_event(self.connection,
                                         datetime.now().astimezone().isoformat(timespec="seconds"),
                                         uuid4().hex[:12])
            except sqlite3.Error:
                pass
            self.schedule_backup()
            self.status.set(result)
            return

        if not result.reply:
            self.status.set(empty_reply_status(result.finish_reason, result.reasoning))
            if result.reasoning:
                self.show_reasoning(result.reasoning)
            return
        try:
            saved = save_turn(self.connection, question, result)
            note_status = saved.note_status
        except sqlite3.Error:
            self.append("你", question)
            self.append("续川", result.reply, result.reasoning, program_status=result.program_status)
            self.status.set("已收到回复，但写入本地记录失败。")
            return

        self.schedule_backup()
        # R-07: use the row numbers returned by save_turn() instead of guessing the newest rows.
        program_status = reply_program_status_content(self.connection, saved.reply_id)[0]
        self.append("你", question, row_id=saved.question_id)
        self.append("续川", result.reply, result.reasoning, row_id=saved.reply_id, program_status=program_status)
        self.refresh_context_colors()
        self.compose.delete("1.0", "end")
        if not open_record:
            self.search_entry.delete(0, "end")
        self.clear_draft_quotes()
        self.quote = ""
        self.attachments = ()
        self.refresh_draft()
        self.compose.focus_set()
        status = "回复已保存。"
        if note_status == "已新增":
            status += " 已新增一条自动笔记。"
        elif note_status == "待确认":
            status += " 自动笔记待确认。"
        elif note_status == "已有相同笔记":
            status += " 已有相同笔记。"
        if "total_tokens" in result.usage:
            status += f" 本轮用量 {result.usage['total_tokens']} tokens。"
        if result.finish_reason == "length":
            status += " 已达到输出长度上限。"
        if saved.archive_warning:
            status += " " + saved.archive_warning
        if saved.delivery_reply_id:
            delivery = output_turn_counts(self.connection, saved.delivery_reply_id)
            status += f" 本轮待人工决定 {delivery['待人工决定']} 项，未受理 {len(delivery['未受理'])} 项。"
        self.status.set(status)
        if note_status == "待确认":
            pending_note = pending_note_id_for_reply(self.connection, saved.reply_id)
            if pending_note:
                self.review_queue.append(("笔记", pending_note[0]))
        self.refresh_note_views()
        pending_request = saved.requirement_request_id
        if pending_request is not None:
            self.review_queue.append(("需求单", pending_request))
        pending_appendix = saved.appendix_request_id
        if pending_appendix is not None:
            self.review_queue.append(("附录", pending_appendix))
        if pending_request is not None or pending_appendix is not None:
            self.refresh_archive_views()
        self.root.after_idle(self.offer_pending_review)
        if open_record:
            self.show_current_program_record(program_status)
        if result.proposal:
            receipts = memory_receipts(self.connection)[:len(result.proposal)]
            receipt = receipts[0]
            if self.approval_window is not None and self.approval_window.winfo_exists():
                self.refresh_approvals()
            if any(entry["状态"] == "待审批" for entry in receipts):
                self.root.after_idle(self.show_memory_approval, True)
            if receipt["状态"] != "待审批":
                self.status.set(f"记忆请求 #{receipt['编号']}：{receipt['状态']}。{receipt['说明']}")
