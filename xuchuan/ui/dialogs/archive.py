"""Desktop user-interface components."""

from datetime import datetime
from tkinter import ttk
from xuchuan import config
from xuchuan.config import MODEL
from xuchuan.config import URL
from xuchuan.domain.archive import appendix_review_row
from xuchuan.domain.archive import decide_appendix
from xuchuan.domain.archive import decide_requirements
from xuchuan.domain.archive import latest_requirements
from xuchuan.domain.archive import list_appendices
from xuchuan.domain.archive import pending_requirements
from xuchuan.domain.archive import requirement_review_row
from xuchuan.domain.notes import approve_note
from xuchuan.domain.notes import discard_pending_note
from xuchuan.domain.notes import note_review_row
from xuchuan.domain.submissions import RequirementsApprovalError
from xuchuan.domain.submissions import requirements_identifier
from xuchuan.tools.local_files import ReadApprovalClick
from xuchuan.tools.local_files import ReadScope
from xuchuan.ui.chat_view import display_local_record
from xuchuan.ui.theme import SURFACE
from xuchuan.ui.widgets import DarkScrolledText
from xuchuan.ui.widgets import new_dialog
from xuchuan.ui.widgets import shared_table_style
import sqlite3
import tkinter as tk

class ArchiveDialogsMixin:
    def show_requirements(self):
        dialog = new_dialog(self.root)
        dialog.title("需求单 · 本机存档")
        dialog.geometry("660x490")
        folder = str(config.REQUIREMENTS_FILE.parent)
        ttk.Label(dialog, text=f"本机归档目录：{folder}\n文件名：{config.REQUIREMENTS_FILE.name}",
                  wraplength=610, padding=(12, 8)).pack(fill="x")
        ttk.Button(dialog, text="复制归档目录",
                   command=lambda: self.copy_archive_folder(folder)).pack(anchor="w", padx=12)
        ttk.Label(dialog, text="格式说明供参考；归档前由程序校验。", padding=(12, 4)).pack(anchor="w")
        ttk.Button(dialog, text="查看附录", command=self.show_appendices).pack(anchor="w", padx=12)
        body = DarkScrolledText(dialog, wrap="word", padx=10, pady=8)
        body.pack(fill="both", expand=True, padx=12, pady=8)
        pending = []
        actions = ttk.Frame(dialog)
        actions.pack(fill="x", padx=12, pady=8)
        selected = ttk.Combobox(actions, state="readonly", width=30)
        selected.pack(side="left")

        def approve():
            index = selected.current()
            if index >= 0:
                self.review_item("需求单", pending[index][0])

        ttk.Button(actions, text="查看待审批需求单", command=approve).pack(side="left", padx=6)

        def refresh():
            index = selected.current()
            previous = pending[index][0] if index >= 0 else None
            pending[:] = pending_requirements(self.connection)
            selected.configure(values=[f"{requirements_identifier(content) or '历史无编号'} · #{number}"
                                       for number, content in pending])
            if pending:
                selected.current(next((i for i, (number, _) in enumerate(pending) if number == previous), 0))
                actions.pack(fill="x", padx=12, pady=8)
            else:
                selected.set("")
                actions.pack_forget()
            last = latest_requirements(self.connection)
            identifier = last.get("需求单编号")
            dialog.title("需求单 · 本机存档" + (f" · {identifier}" if identifier else ""))
            display_local_record(body, last.get("原文", "尚无已批准的需求单，请让续川提交一份需求单。"))

        self.watch_archive_view(dialog, refresh, self.archive_views)

    def show_appendices(self):
        dialog = new_dialog(self.root, "附录 · 本机归档", "715x535")
        ttk.Label(dialog, text="提交先列为待审批，批准后归档为只读记录。", padding=8).pack(anchor="w")
        records = []
        selected = ttk.Combobox(dialog, state="readonly", width=42)
        selected.pack(anchor="w", padx=8)
        body = DarkScrolledText(dialog, wrap="word", state="disabled")
        body.pack(fill="both", expand=True, padx=8, pady=8)

        def render(event=None):
            index = selected.current()
            text = "暂无附录记录。"
            review.state(["disabled"])
            if index >= 0:
                number, _, status, content = records[index]
                identifier = requirements_identifier(content) or "编号不可用"
                text = f"附录 #{number} · 所属需求单 {identifier}\n人工决定：{status}\n\n{content}"
                if status == "待审批":
                    review.state(["!disabled"])
            display_local_record(body, text)

        def approve():
            index = selected.current()
            if index >= 0:
                self.review_item("附录", records[index][0])

        def refresh():
            index = selected.current()
            previous = records[index][0] if index >= 0 else None
            records[:] = list_appendices(self.connection)
            selected.configure(values=[
                f"#{number} · {requirements_identifier(content) or '编号不可用'} · {when} · {status}"
                for number, when, status, content in records
            ])
            if records:
                selected.current(next((i for i, row in enumerate(records) if row[0] == previous), 0))
            else:
                selected.set("")
            render()

        review = ttk.Button(dialog, text="查看待审批附录", command=approve)
        review.pack(anchor="e", padx=8, pady=8)
        selected.bind("<<ComboboxSelected>>", render)
        self.watch_archive_view(dialog, refresh, self.archive_views)

    def copy_archive_folder(self, folder):
        self.root.clipboard_clear()
        self.root.clipboard_append(folder)
        self.status.set("已复制需求单归档目录。")

    def watch_archive_view(self, dialog, refresh, views):
        def remove(event):
            if event.widget is dialog:
                views.discard(refresh)

        views.add(refresh)
        dialog.bind("<Destroy>", remove, add="+")
        refresh()

    def refresh_archive_views(self):
        for refresh in tuple(self.archive_views):
            refresh()

    def review_item(self, kind, number):
        if self.item_approval is not None and self.item_approval.winfo_exists():
            self.review_queue.append((kind, number))
            return
        if kind == "笔记":
            row = note_review_row(self.connection, number)
        elif kind == "附录":
            row = appendix_review_row(self.connection, number)
        else:
            row = requirement_review_row(self.connection, number)
        if row is None:
            self.offer_pending_review()
            return
        when, content, source, question = row
        dialog = new_dialog(self.root)
        self.item_approval = dialog
        dialog.configure(background=SURFACE)
        identifier = requirements_identifier(content) if kind == "需求单" else ""
        dialog.title(f"{kind}审批 {identifier or f'#{number}'} · 待确认")
        dialog.geometry("680x480")
        body = DarkScrolledText(dialog, wrap="word", padx=10, pady=8)
        body.pack(fill="both", expand=True, padx=12, pady=10)
        reason = f"\n原始提问：{question}" if question else ""
        display_local_record(body, f"程序记录：{kind} #{number} · {when}\n人工决定：待确认\n缘由：{source}{reason}\n\n{content}")
        feedback = ttk.Label(dialog, wraplength=620, padding=(12, 0))
        feedback.pack(fill="x")

        def finish(decision=None):
            if decision:
                try:
                    if kind == "笔记":
                        action = approve_note if decision == "已批准" else discard_pending_note
                        changed = action(self.connection, number)
                    else:
                        decide = decide_appendix if kind == "附录" else decide_requirements
                        changed = decide(self.connection, number, decision)
                    if not changed:
                        feedback.configure(text=f"这条{kind}已经处理。")
                        return
                except RequirementsApprovalError as error:
                    feedback.configure(text=str(error))
                    self.status.set(str(error))
                    return
                except (sqlite3.Error, OSError, UnicodeError):
                    warning = "审批或普通文件存档失败，请重试。"
                    feedback.configure(text=warning)
                    self.status.set(warning)
                    return
                self.schedule_backup()
                self.refresh_pending_program_records(kind, number)
                self.status.set(f"{kind}回执 #{number} · {decision}。")
                if kind == "需求单" and decision == "已批准":
                    self.archive_warning.set("")
                if kind == "笔记":
                    self.refresh_note_views()
                else:
                    self.refresh_archive_views()
            dialog.destroy()
            self.item_approval = None
            self.root.after_idle(self.offer_pending_review)

        actions = ttk.Frame(dialog, padding=8)
        actions.pack(fill="x", padx=10)
        for label, option in (("批准", "已批准"), ("驳回", "已驳回"), ("稍后", None)):
            ttk.Button(actions, text=label, command=lambda value=option: finish(value)).pack(side="left", padx=4)
        dialog.protocol("WM_DELETE_WINDOW", finish)

    def offer_pending_review(self):
        if not self.review_queue or self.item_approval is not None:
            return
        if self.send_button.instate(["disabled"]) or self.compose.get("1.0", "end-1c").strip() or self.draft_quote_positions():
            self.root.after(1200, self.offer_pending_review)
        else:
            self.review_item(*self.review_queue.pop(0))

    def choose_file_batch(self, items):
        scoped = bool(items and isinstance(items[0][0], ReadScope))
        turn = getattr(self, "turn_approval", None)
        if turn is None:
            window = dialog = new_dialog(self.root, "允许发送文件内容？")
        else:
            window, dialog = turn.open("文件授权")
            turn.close_page = dialog.destroy
        shared_table_style(window, self.fonts["strong"])

        panel = ttk.Frame(dialog, padding=12)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)

        ttk.Label(
            panel, text=f"点第三列勾选允许发送的文件。模型：{MODEL}\n对话地址：{URL}\n整份附件地址：https://api.deepseek.com/files"
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))

        visible_rows = 6
        columns = ("number", "name", "allow", "range", "size") if scoped else ("number", "name", "allow")
        table = ttk.Treeview(
            panel, columns=columns, show="headings",
            height=max(1, min(visible_rows, len(items))), selectmode="none",
            style="Notes.Treeview",
        )
        headings = [("number", "序号", 45), ("name", "文件名", 280), ("allow", "允许", 50)]
        if scoped:
            headings.extend([("range", "请求范围 [起, 止)", 160), ("size", "文件大小（字节）", 118)])
        for column, title, width in headings:
            table.heading(column, text=title)
            table.column(column, width=width, stretch=column == "name",
                         anchor="w" if column == "name" else "center")
        table.grid(row=1, column=0, sticky="nsew")
        if len(items) > visible_rows:
            scrollbar = ttk.Scrollbar(panel, command=table.yview)
            scrollbar.grid(row=1, column=1, sticky="ns")
            table.configure(yscrollcommand=scrollbar.set)

        checked, result = set(), set()
        click_evidence = []
        detail = tk.StringVar(master=dialog)
        for number, (item, _) in enumerate(items, 1):
            values = (number, item.path.name, "☐", f"[{item.start:,}, {item.end:,})", f"{item.size:,}") if scoped else (number, item.name, "☐")
            table.insert("", "end", iid=str(number), values=values)

        def toggle(row):
            if row in checked:
                checked.remove(row)
            else:
                checked.add(row)
            table.set(row, "allow", "☑" if row in checked else "☐")
            if len(items) != 1:
                approve.state(["!disabled"] if checked else ["disabled"])

        def click(event):
            row = table.identify_row(event.y)
            if row:
                table.focus(row)
                path, notice = items[int(row) - 1]
                detail.set(f"{notice}\n{path.path if scoped else path}")
                if table.identify_column(event.x) == "#3":
                    toggle(row)
            return "break"

        def space(event):
            row = table.focus()
            if row:
                toggle(row)
            return "break"

        def confirm():
            rows = checked if len(items) != 1 else {"1"}
            result.update(items[int(row) - 1][0] for row in rows)
            if scoped:
                click_evidence.append(ReadApprovalClick(result, turn.step if turn else 1,
                                                        datetime.now().astimezone().isoformat(timespec="milliseconds")))
            dialog.destroy()

        ttk.Label(panel, textvariable=detail, wraplength=500).grid(
            row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        actions = ttk.Frame(panel)
        actions.grid(row=3, column=0, columnspan=2, sticky="e", pady=(8, 0))
        approve = ttk.Button(
            actions, text="批准此文件" if len(items) == 1 else "批准所选",
            command=confirm,
        )
        approve.pack(side="left", padx=4)
        if len(items) != 1:
            approve.state(["disabled"])
        ttk.Button(actions, text="驳回", command=dialog.destroy).pack(side="left", padx=4)
        ttk.Button(actions, text="稍后", command=dialog.destroy).pack(side="left", padx=4)

        table.bind("<Button-1>", click)
        table.bind("<space>", space)
        escape = window.bind("<Escape>", lambda event: dialog.destroy())
        dialog.update_idletasks()
        if turn is None:
            window.minsize(dialog.winfo_reqwidth(), dialog.winfo_reqheight())
        window.grab_set()
        if items:
            table.focus("1")
        table.focus_set()
        self.root.wait_window(dialog)
        if turn is not None:
            turn.close_page = None
            if turn.window is not None:
                window.unbind("<Escape>", escape)
                turn.between_steps()
        return click_evidence[0] if click_evidence else result
