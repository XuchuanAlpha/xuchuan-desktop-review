"""Desktop user-interface components."""

from datetime import datetime
from tkinter import ttk
from xuchuan.domain.submissions import ARCHIVE_LIMIT_DEFAULTS
from xuchuan.limits import ARCHIVE_LIMITS, LIMITS
from xuchuan.ui.strings_zh import UI_LIMIT_LABELS, UI_LIMIT_UNITS
from xuchuan.domain.settings import LIMIT_DEFAULTS
from xuchuan.domain.settings import LIMIT_RANGES
from xuchuan.domain.settings import USAGE_SCOPE_NOTICE
from xuchuan.domain.settings import change_reasoning_preference
from xuchuan.domain.settings import daily_usage
from xuchuan.domain.settings import desktop_limits
from xuchuan.domain.settings import reasoning_display
from xuchuan.domain.settings import reasoning_preference
from xuchuan.domain.settings import save_limit_markers
from xuchuan.domain.settings import valid_desktop_limits
from xuchuan.domain.submissions import archive_byte_limits
from xuchuan.domain.submissions import valid_archive_limits
from xuchuan.storage.db import unit_of_work
from xuchuan.ui.widgets import DarkScrolledText
from xuchuan.ui.widgets import messagebox
from xuchuan.ui.widgets import new_dialog
import sqlite3
import tkinter as tk

class SettingsDialogsMixin:
    def show_desktop_limits(self):
        existing = getattr(self, "limits_window", None)
        if existing is not None and existing.winfo_exists():
            existing.lift()
            return
        dialog = self.limits_window = new_dialog(self.root, "对话与今日用量")
        panel = ttk.Frame(dialog, padding=12)
        panel.pack(fill="both", expand=True)
        usage = tk.StringVar(master=dialog)
        ttk.Label(panel, textvariable=usage).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(panel, text=USAGE_SCOPE_NOTICE, wraplength=420).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(4, 10))
        fields = []
        labels = ("近期对话条数", "近期对话总字符预算", "每日 token 提醒阈值")
        for row, (label, value, (low, high)) in enumerate(
                zip(labels, desktop_limits(self.connection), LIMIT_RANGES), start=2):
            ttk.Label(panel, text=f"{label}（默认 {LIMIT_DEFAULTS[row - 2]:,}，范围 {low:,}–{high:,}）").grid(
                row=row, column=0, sticky="w", pady=4, padx=(0, 12))
            entry = ttk.Entry(panel, width=15)
            self.pinyin.attach(entry)
            entry.insert(0, str(value))
            entry.grid(row=row, column=1, sticky="w")
            fields.append(entry)
        ttk.Label(panel, text="达到阈值的 90% 时进行提醒。确认后仍可继续发送。",
                  wraplength=420).grid(row=5, column=0, columnspan=2, sticky="w", pady=8)
        archive_fields = []
        for row, (label, value) in enumerate(zip(
                ("需求单上限（UTF-8 字节）", "附录上限（UTF-8 字节）"), archive_byte_limits(self.connection)
        ), start=6):
            limit = LIMITS[ARCHIVE_LIMITS[row - 6]]
            default = ARCHIVE_LIMIT_DEFAULTS[row - 6]
            ttk.Label(panel, text=f"{label}（默认 {default:,}，最小 {limit.minimum:,}）").grid(
                row=row, column=0, sticky="w", pady=4, padx=(0, 12))
            entry = ttk.Entry(panel, width=15)
            self.pinyin.attach(entry)
            entry.insert(0, str(value))
            entry.grid(row=row, column=1, sticky="w")
            archive_fields.append(entry)

        def refresh_usage():
            if dialog.winfo_exists():
                now = datetime.now().astimezone()
                _, _, threshold = desktop_limits(self.connection)
                usage.set(f"{now:%Y-%m-%d} · 已记录 {daily_usage(self.connection, now):,} / {threshold:,} tokens")
                self.root.after(1000, refresh_usage)

        def save():
            try:
                limits = [int(field.get().strip()) for field in fields]
                archive_limits = [int(field.get().strip()) for field in archive_fields]
                if not valid_desktop_limits(limits) or not valid_archive_limits(archive_limits):
                    raise ValueError("Invalid limits")
                with unit_of_work(self.connection):
                    save_limit_markers(self.connection, limits, archive_limits)
            except ValueError:
                messagebox.showwarning("设置未保存", "请输入各字段范围内的整数。", parent=dialog)
                return
            except sqlite3.Error:
                messagebox.showerror("设置未保存", "无法写入本地设置。", parent=dialog)
                return
            self.refresh_context_colors()
            self.schedule_backup()
            dialog.destroy()

        fixed = ttk.LabelFrame(panel, text="固定限额（本版本不可修改）", padding=(8, 4))
        fixed.grid(row=8, column=0, columnspan=2, sticky="nsew", pady=(8, 4))
        panel.rowconfigure(8, weight=1)
        panel.columnconfigure(0, weight=1)
        fixed.rowconfigure(0, weight=1)
        fixed.columnconfigure(0, weight=1)
        table = ttk.Treeview(fixed, columns=("label", "value", "unit"), show="headings", height=4,
                             style="Notes.Treeview")
        for col, label, width in (("label", "名称", 240), ("value", "数值", 130), ("unit", "单位", 65)):
            table.heading(col, text=label)
            table.column(col, width=width, anchor="w")
        scroll = ttk.Scrollbar(fixed, orient="vertical", command=table.yview)
        table.configure(yscrollcommand=scroll.set)
        table.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        for name, limit in LIMITS.items():
            if limit.adjustable:
                continue
            value = f"{limit.default:,}"
            if limit.minimum is not None and limit.maximum is not None and limit.minimum != limit.maximum:
                value = f"{limit.minimum:,}–{limit.maximum:,}"
            table.insert("", "end", values=(UI_LIMIT_LABELS[name], value, UI_LIMIT_UNITS[limit.unit]))
        ttk.Label(panel, text="自动备份保留时间可在备份设置中修改。").grid(
            row=9, column=0, columnspan=2, sticky="w", pady=(0, 6))
        ttk.Button(panel, text="保存设置", command=save).grid(row=10, column=0, sticky="w")
        ttk.Button(panel, text="关闭", command=dialog.destroy).grid(row=10, column=1, sticky="e")
        refresh_usage()

    def save_reasoning_preference(self, event=None):
        try:
            change_reasoning_preference(self.connection, self.reasoning_effort.get())
        except (sqlite3.Error, ValueError):
            messagebox.showerror("推理强度", "保存失败，已恢复原设置。", parent=self.root)
        record = reasoning_preference(self.connection)
        self.reasoning_effort.set(record["value"])
        self.reasoning_status.set(reasoning_display(record))

    def show_integrity_notice(self, files):
        self.integrity_notice.set(
            "文件校验不一致：" + "、".join(files) + "。仅核对完整性，不证明来源真实性。" if files else ""
        )

    def toggle_settings(self):
        if self.settings.winfo_ismapped():
            self.settings.grid_remove()
        else:
            self.settings.grid()

    def show_reasoning(self, reasoning):
        dialog = new_dialog(self.root)
        dialog.title("续川 DS · 思考")
        dialog.geometry("710x500")
        dialog.minsize(420, 300)
        panel = ttk.Frame(dialog, padding=14)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="DeepSeek API 返回的思考内容").pack(anchor="w", pady=(0, 8))
        viewer = DarkScrolledText(panel, wrap="word", padx=10, pady=8,
                                           font=self.fonts["body"])
        viewer.insert("1.0", reasoning)
        viewer.configure(state="disabled")
        viewer.pack(fill="both", expand=True)
