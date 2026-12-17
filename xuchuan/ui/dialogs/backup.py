"""Desktop user-interface components."""

from datetime import datetime
from datetime import timedelta
from pathlib import Path
from tkinter import filedialog
from tkinter import ttk
from xuchuan import config
from xuchuan import errors as _errors
from xuchuan.ui import strings_zh as _sz
from xuchuan.domain.settings import backup_retention
from xuchuan.domain.settings import snapshot_database
from xuchuan.domain.settings import store_retention
from xuchuan.storage.backup import backup_conversation_count
from xuchuan.storage.backup import backup_database
from xuchuan.storage.backup import backup_file_evidence
from xuchuan.storage.backup import compact_database
from xuchuan.storage.backup import manual_backup
from xuchuan.ui.widgets import messagebox
from xuchuan.ui.widgets import new_dialog
import os
import sqlite3
import tkinter as tk

def _restore_count_line(path):
    count = backup_conversation_count(path)
    if count is None:
        return _sz.UI_BACKUP_RESTORE_COUNT_UNKNOWN
    if count == 0:
        return _sz.UI_BACKUP_RESTORE_COUNT_EMPTY
    return _sz.UI_BACKUP_RESTORE_COUNT.format(count=count)


def choose_restore(parent):
    path = filedialog.askopenfilename(
        parent=parent, title="选择要恢复的续川备份",
        initialdir=str(config.BACKUP_DIRECTORY if config.BACKUP_DIRECTORY.is_dir() else config.DATABASE.parent),
        filetypes=[("SQLite 备份", "*.sqlite"), ("所有文件", "*")],
    )
    if path:
        chosen = Path(path)
        count_line = _restore_count_line(chosen)
        if messagebox.askyesno(
            "恢复续川记忆",
            f"要恢复这份备份吗？\n{chosen.name}\n{count_line}\n\n"
            "恢复后，聊天和记忆会回到备份时间。现有数据库会另行保留。",
            parent=parent,
        ):
            return chosen
    return None

class BackupDialogsMixin:
    def schedule_backup(self):
        self.backup_generation += 1
        self.backup_owed = True
        if self.pending_backup is not None:
            self.root.after_cancel(self.pending_backup)
        self.pending_backup = self.root.after(350, self.flush_backup)

    def flush_backup(self, announce=False):
        target_generation = self.backup_generation
        if self.pending_backup is not None:
            self.root.after_cancel(self.pending_backup)
            self.pending_backup = None
        try:
            evidence = backup_file_evidence(snapshot_database(self.connection, config.BACKUP_DIRECTORY))
        except (OSError, sqlite3.Error) as error:
            self.backup_owed = True
            self.status.set(f"备份失败：{error}")
            return False
        if self.backup_generation == target_generation:
            self.backup_owed = False
        if announce:
            self.status.set(
                f"已核对备份文件：{evidence['文件名']}（{evidence['大小（字节）']:,} 字节）"
            )
        return True

    def backup_now(self):
        try:
            evidence = backup_file_evidence(manual_backup(self.connection, config.BACKUP_DIRECTORY))
        except (OSError, sqlite3.Error) as error:
            messagebox.showerror("手动备份失败", str(error), parent=self.root)
        else:
            self.status.set(f"手动备份已保存：{evidence['文件名']}")

    def edit_retention(self):
        dialog = new_dialog(self.root)
        dialog.title("自动备份保留设置")
        dialog.resizable(False, False)
        panel = ttk.Frame(dialog, padding=16)
        panel.pack(fill="both", expand=True)
        current_hours, current_days = backup_retention(self.connection)
        hours = tk.StringVar(master=dialog, value=str(current_hours))
        days = tk.StringVar(master=dialog, value=str(current_days))
        for row, (label, value) in enumerate((
            ("小时快照保留（小时）", hours), ("日快照保留（天）", days)
        )):
            ttk.Label(panel, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=4)
            field = ttk.Entry(panel, textvariable=value, width=9)
            field.grid(row=row, column=1, sticky="w")
            self.pinyin.attach(field)
        ttk.Label(panel, text="只清理超期的自动快照。手动备份保留。").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(6, 8)
        )

        def persist():
            try:
                retention = (int(hours.get()), int(days.get()))
                if min(retention) < 1:
                    raise ValueError
                # Check the numbers fit both SQLite and the time arithmetic.
                datetime.now() - timedelta(hours=retention[0])
                datetime.now() - timedelta(days=retention[1])
                store_retention(self.connection, *retention)
            except (ValueError, OverflowError):
                messagebox.showerror("保留设置", "请输入可用的正整数。", parent=dialog)
                return
            except sqlite3.Error as error:
                messagebox.showerror("保留设置", str(error), parent=dialog)
                return
            self.schedule_backup()
            self.status.set("保留设置已保存，将在下一次自动备份时应用。")
            dialog.destroy()

        ttk.Button(panel, text="保存", command=persist).grid(row=3, column=1, sticky="e")
        dialog.transient(self.root)

    def vacuum_now(self):
        if self.send_button.instate(["disabled"]):
            self.status.set("请等当前回复完成，再整理数据库。")
            return
        if not messagebox.askyesno(
            "整理数据库", "整理可回收的磁盘空间。程序会先保留一份独立备份，再校验整理后的数据。继续？",
            parent=self.root,
        ):
            return
        try:
            before, after, safeguard = compact_database(self.connection, config.DATABASE, config.BACKUP_DIRECTORY)
        except (OSError, sqlite3.Error) as error:
            messagebox.showerror("整理数据库失败", str(error), parent=self.root)
            return
        if safeguard is None:
            self.status.set("没有可回收的空闲页。")
        else:
            self.schedule_backup()
            messagebox.showinfo(
                "整理完成", f"整理前 {before:,} 字节，整理后 {after:,} 字节。\n"
                f"整理前备份：{safeguard.name}", parent=self.root
            )

    def export_backup(self):
        destination = filedialog.asksaveasfilename(
            parent=self.root, title="导出续川备份", defaultextension=".sqlite",
            initialfile=f"xuchuan-backup-{datetime.now():%Y-%m-%d}.sqlite",
            filetypes=[("SQLite 数据库", "*.sqlite")],
        )
        if not destination:
            return
        path = Path(destination)
        try:
            if path.resolve() in {config.DATABASE.resolve(), Path(str(config.DATABASE) + "-wal").resolve(),
                                  Path(str(config.DATABASE) + "-shm").resolve(),
                                  Path(str(config.DATABASE) + "-journal").resolve()}:
                raise _errors.make_error(ValueError, "backup_export_backup_l144", _sz.UI_BACKUP_EXPORT_OVERWRITE)
            backup_database(self.connection, path)
        except (OSError, sqlite3.Error, ValueError) as error:
            messagebox.showerror("续川备份", str(error), parent=self.root)
        else:
            self.status.set("备份已导出并通过检查。")

    def open_backups(self):
        try:
            config.BACKUP_DIRECTORY.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                os.startfile(config.BACKUP_DIRECTORY)
            else:
                messagebox.showinfo("备份目录", str(config.BACKUP_DIRECTORY), parent=self.root)
        except OSError as error:
            messagebox.showerror("备份目录", str(error), parent=self.root)

    def request_restore(self):
        if self.send_button.instate(["disabled"]):
            self.status.set("请等当前回复完成，再恢复备份。")
            return
        if self.memory_window is not None and self.memory_window.winfo_exists():
            self.status.set("请先保存并关闭「长期记忆」窗口。")
            return
        source = choose_restore(self.root)
        if source is not None:
            if self.pending_backup is not None:
                self.root.after_cancel(self.pending_backup)
                self.pending_backup = None
            self.backup_owed = False
            self.restore_source = source
            self.root.quit()
