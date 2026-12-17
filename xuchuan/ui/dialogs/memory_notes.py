"""Desktop user-interface components."""

from tkinter import ttk
from xuchuan.config import MEMORY_LIMIT
from xuchuan.domain.memory import archive_memory_request
from xuchuan.domain.memory import category_sections
from xuchuan.domain.memory import decide_memory_request
from xuchuan.domain.memory import has_pending_memory_request
from xuchuan.domain.memory import list_memory_requests
from xuchuan.domain.memory import long_term_memory
from xuchuan.domain.memory import reject_invalid_request
from xuchuan.domain.memory import save_memory
from xuchuan.domain.memory import stage_memory_request
from xuchuan.domain.notes import approve_note
from xuchuan.domain.notes import discard_pending_note
from xuchuan.domain.notes import list_notes_and_failures
from xuchuan.domain.notes import set_note_revoked
from xuchuan.domain.outputs import output_failure_content
from xuchuan.storage.db import unit_of_work
from xuchuan.ui.chat_view import display_local_record
from xuchuan.ui.ime_windows import place_editor_caret
from xuchuan.ui.theme import INK
from xuchuan.ui.theme import LIGHT
from xuchuan.ui.theme import SURFACE
from xuchuan.ui.widgets import DarkScrolledText
from xuchuan.ui.widgets import messagebox
from xuchuan.ui.widgets import new_dialog
from xuchuan.ui.widgets import shared_table_style
import sqlite3
import tkinter as tk

class MemoryNotesDialogsMixin:
    def edit_memory(self):
        if self.memory_window is not None and self.memory_window.winfo_exists():
            self.memory_window.deiconify()
            self.memory_window.lift()
            self.memory_window.focus_set()
            return

        # A modal grab on a transient window can block restoration of its
        # minimized parent on Windows. Keep this editor independently accessible.
        dialog = new_dialog(self.root)
        self.memory_window = dialog
        dialog.title("续川 · 长期记忆")
        dialog.geometry("700x500")
        dialog.minsize(480, 340)

        panel = ttk.Frame(dialog, padding=16)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        ttk.Label(
            panel,
            text="记下值得长期保留的经历、约定和判断。保存后，每轮都会把这份记录发给 DeepSeek。",
            wraplength=640,
        ).grid(row=0, column=0, sticky="w", pady=(0, 8))
        editor = DarkScrolledText(
            panel, wrap="word", undo=True, padx=10, pady=8, height=8,
            font=("Microsoft YaHei UI", 11),
        )
        editor_base = long_term_memory(self.connection)
        editor.insert("1.0", editor_base)
        editor.grid(row=1, column=0, sticky="nsew")
        editor.bind("<Button-1>", place_editor_caret, add="+")
        self.pinyin.attach(editor)

        def persist():
            content = editor.get("1.0", "end-1c").strip()
            if len(content) > MEMORY_LIMIT:
                messagebox.showwarning(
                    "长期记忆", f"请把记录整理到 {MEMORY_LIMIT} 字符以内。", parent=dialog
                )
                return
            try:
                if long_term_memory(self.connection) != editor_base:
                    messagebox.showwarning(
                        "长期记忆已变化", "请先复制草稿，再关闭并重开本窗口核对最新内容。", parent=dialog
                    )
                    return
                save_memory(self.connection, content)
            except sqlite3.Error:
                messagebox.showerror("长期记忆", "保存失败，请重试。", parent=dialog)
                return
            self.schedule_backup()
            self.status.set("长期记忆已保存，下次提问时会带上。")
            dialog.destroy()

        actions = ttk.Frame(panel)
        actions.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        ttk.Button(actions, text="保存", command=persist).pack(side="right")
        ttk.Button(actions, text="取消", command=dialog.destroy).pack(side="right", padx=(0, 8))
        dialog.bind("<Control-s>", lambda event: persist())
        editor.focus_set()

    def show_notes(self):
        dialog = new_dialog(self.root)
        dialog.title("续川 · 自动笔记")
        dialog.geometry("700x470")
        dialog.minsize(480, 360)
        dialog.transient(self.root)
        panel = ttk.Frame(dialog, padding=14)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        ttk.Label(panel, text="选中笔记可查看原始提问和资料类型。每轮提供最近 8 条可使用的笔记。").grid(
            row=0, column=0, sticky="w", pady=(0, 7)
        )
        shared_table_style(dialog, self.fonts["strong"])
        listing = ttk.Treeview(panel, columns=("id", "time", "content"), show="headings", style="Notes.Treeview",
                               selectmode="browse")
        for key, label, width in (("id", "序号", 55), ("time", "时间", 145), ("content", "内容", 445)):
            listing.heading(key, text=label)
            listing.column(key, width=width, stretch=(key == "content"))
        listing.grid(row=1, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(panel, command=listing.yview)
        scrollbar.grid(row=1, column=1, sticky="ns")
        listing.configure(yscrollcommand=scrollbar.set)
        detail = DarkScrolledText(panel, height=7, wrap="word", state="disabled")
        detail.grid(row=2, column=0, columnspan=2, sticky="ew", pady=8)
        notes = []

        def render(event=None):
            selection = listing.selection()
            if selection:
                number, date, note, revoked, question, source, pending, reason, reply_id = notes[listing.index(selection[0])]
                if number < 0:
                    note = output_failure_content(self.connection, -number)[0]
                    state = f"未存为笔记 · 回复 #{reply_id} · {reason}"
                else:
                    state = "待确认" if pending else "已驳回" if reason else "已撤销" if revoked else "可使用"
                provenance = f"\n本轮资料来源：{source}" if source else ""
                text = f"{date}  {state}{provenance}\n\n{note}\n\n原始提问：{question}"
                approve_button.configure(state="normal" if pending else "disabled")
                toggle_button.configure(text="驳回笔记" if pending else "恢复笔记" if revoked else "撤销笔记",
                                        state="normal" if number > 0 and not reason else "disabled")
            else:
                text = "续川还没有留下自动笔记。" if not notes else ""
                toggle_button.configure(state="disabled")
                approve_button.configure(state="disabled")
            display_local_record(detail, text)

        def refresh():
            selection = listing.selection()
            selected_id = selection[0] if selection else None
            index = listing.index(selected_id) if selected_id is not None else 0
            notes[:] = list_notes_and_failures(self.connection)
            listing.delete(*listing.get_children())
            listing.tag_configure("stripe", background="#20374a")
            listing.tag_configure("revoked", foreground="#c6cfdb")
            for note_id, date, note, revoked, _, _, pending, reason, _ in notes:
                state = "【未存为笔记】" if note_id < 0 else "【待确认】" if pending else "【已驳回】" if reason else "【已撤销】" if revoked else ""
                title = state + " ".join(note.split())
                tags = (("stripe",) if note_id % 2 else ()) + (("revoked",) if revoked else ())
                listing.insert("", "end", iid=str(note_id), values=(note_id, date, title), tags=tags)
            if notes:
                target = selected_id if selected_id is not None and listing.exists(selected_id) else str(
                    notes[min(index, len(notes) - 1)][0]
                )
                listing.selection_set(target)
                listing.see(target)
            render()

        def toggle():
            selection = listing.selection()
            if selection:
                index = listing.index(selection[0])
                note_id, _, _, revoked, _, _, pending, reason, _ = notes[index]
                if note_id < 0 or reason:
                    return
                try:
                    if pending:
                        discard_pending_note(self.connection, note_id)
                        self.refresh_pending_program_records("笔记", note_id)
                    else:
                        set_note_revoked(self.connection, note_id, not revoked)
                except sqlite3.Error:
                    messagebox.showerror("自动笔记", "保存失败，请重试。", parent=dialog)
                    return
                self.schedule_backup()
                self.refresh_note_views()

        def approve():
            selection = listing.selection()
            if selection:
                index = listing.index(selection[0])
                if notes[index][0] < 0:
                    return
                try:
                    approve_note(self.connection, notes[index][0])
                    self.refresh_pending_program_records("笔记", notes[index][0])
                except sqlite3.Error:
                    messagebox.showerror("自动笔记", "保存失败，请重试。", parent=dialog)
                    return
                self.schedule_backup()
                self.refresh_note_views()

        buttons = ttk.Frame(panel)
        buttons.grid(row=3, column=0, sticky="e")
        approve_button = ttk.Button(buttons, text="确认并供续川使用", command=approve)
        approve_button.pack(side="left", padx=(0, 8))
        toggle_button = ttk.Button(buttons, text="撤销笔记", command=toggle)
        toggle_button.pack(side="left")
        listing.bind("<<TreeviewSelect>>", render)
        self.watch_archive_view(dialog, refresh, self.note_views)

    def refresh_note_views(self):
        for refresh in tuple(self.note_views):
            refresh()

    def show_current_program_record(self, record):
        dialog = new_dialog(self.root)
        dialog.title("本轮程序记录")
        dialog.geometry("680x390")
        text = DarkScrolledText(dialog, wrap="word", font=self.fonts["body"],
                                         background=LIGHT, foreground=INK)
        text.pack(fill="both", expand=True, padx=14, pady=14)
        text.insert("1.0", record)
        text.configure(state="disabled")

    def show_memory_approval(self, quiet=False):
        if self.approval_window is not None and self.approval_window.winfo_exists():
            self.refresh_approvals()
            if not quiet:
                self.approval_window.deiconify()
                self.approval_window.lift()
            return
        if quiet and not has_pending_memory_request(self.connection):
            return
        dialog = new_dialog(self.root)
        self.approval_window = dialog
        dialog.configure(background=SURFACE)
        dialog.title("记忆审批与提交记录")
        dialog.geometry("800x560")
        dialog.minsize(510, 350)
        panel = ttk.Frame(dialog, padding=14)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)

        shared_table_style(dialog, self.fonts["strong"])
        table = ttk.Treeview(panel, columns=("id", "status", "target", "time"),
                             show="headings", selectmode="browse", style="Notes.Treeview")
        table.tag_configure("stripe", background="#20374a")
        table.tag_configure("invalid", foreground="#ffd1a0")
        for key, label, width in (("id", "编号", 65), ("status", "状态", 120),
                                  ("target", "位置", 290), ("time", "时间", 167)):
            table.heading(key, text=label)
            table.column(key, width=width, stretch=(key == "target"))
        table.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(panel, orient="vertical", command=table.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        table.configure(yscrollcommand=scroll.set)

        detail = DarkScrolledText(panel, height=8, wrap="word", font=self.fonts["body"])
        detail.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(8, 0))
        detail.configure(state="disabled")
        actions = ttk.Frame(panel)
        actions.grid(row=2, column=0, columnspan=2, sticky="e", pady=(10, 0))
        view_filter = tk.StringVar(master=dialog, value="待审批")
        choices = ttk.Combobox(actions, textvariable=view_filter,
                               values=("待审批", "全部记录", "含归档"), state="readonly", width=10)
        choices.pack(side="left", padx=(0, 12))
        choices.bind("<<ComboboxSelected>>", lambda event: refresh())
        rows = {}

        def selected():
            selection = table.selection()
            return rows.get(selection[0]) if selection else None

        def render(event=None):
            row = selected()
            enabled = bool(row and row[1] == "待审批")
            invalid = bool(row and row[1] == "未受理")
            approve.configure(state="normal" if enabled else "disabled")
            reject.configure(state="normal" if enabled or invalid else "disabled")
            correct.configure(state="normal" if invalid else "disabled")
            archive.configure(state="normal" if row and row[1] != "待审批" else "disabled",
                              text="移出归档" if row and row[11] else "归档")
            text = ("当前视图没有记录。可切换到「全部记录」或「含归档」。" if not rows
                    else "选中一条记录查看解析与处理结果。")
            if row:
                number, status, target, created, operation, category, index, reason, error, original, replacement, archived = row
                text = (f"#{number} · {created} · {status}\n位置：{target}\n"
                        f"收到操作：{operation or '未识别'}｜分类：{category or '未识别'}｜"
                        f"申请编号：{index or '未记录'}")
                if archived:
                    text += "\n归档：已归档"
                if error:
                    text += f"\n处理说明：{error}"
                if original or replacement:
                    text += f"\n\n原文\n{original or '（新增）'}\n\n拟修改\n{replacement}"
                if reason:
                    text += f"\n\n理由\n{reason}"
            detail.configure(state="normal")
            detail.delete("1.0", "end")
            detail.insert("1.0", text)
            detail.configure(state="disabled")

        def refresh():
            previous = table.selection()
            old = table.get_children()
            if old:
                table.delete(*old)
            rows.clear()
            mode = view_filter.get()
            for row in list_memory_requests(self.connection, mode):
                item = str(row[0])
                rows[item] = row
                tags = (("stripe",) if len(rows) % 2 else ()) + (("invalid",) if row[1] == "未受理" else ())
                values = (row[0], row[1] + (" · 已归档" if row[11] else ""), row[2], row[3])
                table.insert("", "end", iid=item, values=values, tags=tags)
            if rows:
                choice = previous[0] if previous and previous[0] in rows else next(iter(rows))
                table.selection_set(choice)
                table.see(choice)
            render()

        def decide(accepted):
            row = selected()
            if not row:
                return
            try:
                if row[1] == "未受理" and not accepted:
                    if not reject_invalid_request(self.connection, row[0]):
                        return
                    status = "已驳回"
                elif row[1] == "待审批":
                    status = decide_memory_request(self.connection, row[0], accepted)
                else:
                    return
            except (ValueError, sqlite3.Error) as error:
                messagebox.showerror("记忆审批", str(error), parent=dialog)
                return
            self.refresh_pending_program_records("记忆修改", row[0])
            self.status.set(f"记忆请求 #{row[0]}：{status}。")
            self.schedule_backup()
            refresh()

        def toggle_archive():
            row = selected()
            if not row:
                return
            try:
                if archive_memory_request(self.connection, row[0], not row[11]):
                    self.schedule_backup()
                    refresh()
            except sqlite3.Error as error:
                messagebox.showerror("记忆审批", str(error), parent=dialog)

        def correct_request():
            row = selected()
            if not row or row[1] != "未受理":
                return
            categories = list(dict.fromkeys(section[0] for section in category_sections(
                long_term_memory(self.connection)
            )))
            edit = new_dialog(dialog)
            edit.title(f"修正请求 #{row[0]}")
            edit.geometry("630x440")
            form = ttk.Frame(edit, padding=15)
            form.pack(fill="both", expand=True)
            form.columnconfigure(1, weight=1)
            form.rowconfigure(4, weight=1)
            ttk.Label(form, text=row[8] or "核对原请求后重新提交。", wraplength=570).grid(
                row=0, column=0, columnspan=2, sticky="w", pady=(0, 8)
            )
            ttk.Label(form, text="操作").grid(row=1, column=0, sticky="w")
            operation = ttk.Combobox(form, values=("新增", "替换"), state="readonly", width=10)
            operation.set(row[4] if row[4] in ("新增", "替换") else "新增")
            operation.grid(row=1, column=1, sticky="w")
            ttk.Label(form, text="分类").grid(row=2, column=0, sticky="w", pady=6)
            category = ttk.Combobox(form, values=categories, state="readonly", width=33)
            category.grid(row=2, column=1, sticky="ew")
            if categories:
                category.set(row[5] if row[5] in categories else categories[0])
            number_label = ttk.Label(form, text="原编号")
            number_label.grid(row=3, column=0, sticky="w")
            number = ttk.Entry(form, width=9)
            self.pinyin.attach(number)
            number.grid(row=3, column=1, sticky="w")
            if str(row[6]).isdigit():
                number.insert(0, row[6])
            ttk.Label(form, text="新文").grid(row=4, column=0, sticky="nw", pady=8)
            replacement = DarkScrolledText(form, height=6, wrap="word",
                                                    font=self.fonts["body"])
            replacement.grid(row=4, column=1, sticky="nsew", pady=8)
            replacement.insert("1.0", row[10])
            self.pinyin.attach(replacement)

            def update_operation(event=None):
                for widget in (number_label, number):
                    if operation.get() == "替换":
                        widget.grid()
                    else:
                        widget.grid_remove()

            operation.bind("<<ComboboxSelected>>", update_operation)
            update_operation()

            def resubmit():
                request = {"操作": operation.get(), "分类": category.get(),
                           "新文": replacement.get("1.0", "end-1c").strip(),
                           "理由": row[7] or f"修正请求 #{row[0]}"}
                if request["操作"] == "替换":
                    try:
                        request["编号"] = int(number.get())
                    except ValueError:
                        messagebox.showwarning("修正请求", "替换时请填有效编号。", parent=edit)
                        return
                try:
                    with unit_of_work(self.connection):
                        new_id = stage_memory_request(self.connection, request)
                except sqlite3.Error as error:
                    messagebox.showerror("修正请求", str(error), parent=edit)
                    return
                self.schedule_backup()
                edit.destroy()
                view_filter.set("全部记录")
                refresh()
                if table.exists(str(new_id)):
                    table.selection_set(str(new_id))
                    table.see(str(new_id))
                    render()

            ttk.Button(form, text="重新提交", command=resubmit).grid(row=5, column=1, sticky="e")

        archive = ttk.Button(actions, text="归档", command=toggle_archive)
        archive.pack(side="left", padx=(0, 6))
        correct = ttk.Button(actions, text="修正并重新提交", command=correct_request)
        correct.pack(side="left", padx=(0, 6))
        reject = ttk.Button(actions, text="驳回", command=lambda: decide(False))
        reject.pack(side="left", padx=(0, 6))
        approve = ttk.Button(actions, text="批准并写入", command=lambda: decide(True))
        approve.pack(side="left")
        table.bind("<<TreeviewSelect>>", render)
        self.refresh_approvals = refresh
        refresh()
