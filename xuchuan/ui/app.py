"""Desktop user-interface components."""

from tkinter import font as tkfont
from tkinter import ttk
from xuchuan import config
from xuchuan.agent.context import format_folder_conflicts
from xuchuan.agent.context import task_progress
from xuchuan.domain.integrity import release_integrity
from xuchuan.domain.security_log import record_local_problem
from xuchuan.domain.settings import REASONING_EFFORT_OPTIONS
from xuchuan.domain.settings import load_appearance
from xuchuan.domain.settings import reasoning_display
from xuchuan.domain.settings import reasoning_preference
from xuchuan.ui.chat_view import ATTACHMENT_NOTICE
from xuchuan.ui.chat_view import ChatViewMixin
from xuchuan.ui.chat_view import ComposeMixin
from xuchuan.ui.dialogs.archive import ArchiveDialogsMixin
from xuchuan.ui.dialogs.backup import BackupDialogsMixin
from xuchuan.ui.dialogs.guidance import GuidanceDialogMixin
from xuchuan.ui.dialogs.logs import LogDialogsMixin
from xuchuan.ui.dialogs.memory_notes import MemoryNotesDialogsMixin
from xuchuan.ui.dialogs.settings import SettingsDialogsMixin
from xuchuan.ui.dialogs.turn import TurnMixin
from xuchuan.ui.ime_windows import WindowsPinyinPunctuation
from xuchuan.ui.ime_windows import place_editor_caret
from xuchuan.ui.theme import ACCENT
from xuchuan.ui.theme import FONT
from xuchuan.ui.theme import INK
from xuchuan.ui.theme import LIGHT
from xuchuan.ui.theme import MUTED
from xuchuan.ui.theme import PEER_BUBBLE
from xuchuan.ui.theme import SURFACE
from xuchuan.ui.theme import USER_BUBBLE
from xuchuan.ui.widgets import DarkScrolledText
from xuchuan.ui.widgets import dark_interactions
from xuchuan.ui.widgets import messagebox
from xuchuan.ui.widgets import shared_table_style
import json
import os
import queue
import sqlite3
from xuchuan.domain import submission_guidance as guidance
import tkinter as tk

class Desktop(ChatViewMixin, ComposeMixin, SettingsDialogsMixin, GuidanceDialogMixin, BackupDialogsMixin, MemoryNotesDialogsMixin, ArchiveDialogsMixin, LogDialogsMixin, TurnMixin):
    def __init__(self, root, connection):
        self.root = root
        self.connection = connection
        self.results = queue.Queue()
        self.guidance_enabled = tk.BooleanVar(value=False)
        self.guidance_names = {guidance.PRIMARY} & guidance.active(connection).keys()
        self.integrity_report_state = {}
        self.outbound_approved = {}  # Memory-only display history, scoped to this Desktop/conversation.
        self.memory_window = None
        self.approval_window = None
        self.item_approval = None
        self.review_queue = []
        self.archive_views = set()
        self.note_views = set()
        self.pinyin = WindowsPinyinPunctuation()
        self.pending_backup = None
        self.backup_generation = 0
        self.backup_owed = False
        self.restore_source = None
        root.title("续川 DS")
        root.configure(background=SURFACE)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.geometry("900x760")
        root.minsize(580, 550)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)

        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Vertical.TScrollbar", background="#31495e", troughcolor=SURFACE,
                        bordercolor=SURFACE, lightcolor="#31495e", darkcolor="#31495e", arrowcolor=INK)
        style.map("Vertical.TScrollbar", background=[("active", "#45647e"), ("pressed", "#527796")])

        style.configure(".", background=SURFACE, foreground=INK, fieldbackground=LIGHT,
                        bordercolor=PEER_BUBBLE, lightcolor=PEER_BUBBLE, darkcolor=PEER_BUBBLE,
                        selectbackground=ACCENT, selectforeground=INK)
        style.map("TButton", background=[("active", PEER_BUBBLE)])
        style.configure("Chat.TFrame", background=SURFACE)
        root.option_add("*Menu.background", LIGHT)
        root.option_add("*Menu.foreground", INK)
        root.option_add("*Menu.activeBackground", ACCENT)
        root.option_add("*Menu.activeForeground", INK)
        root.option_add("*Text.background", LIGHT)
        root.option_add("*Text.foreground", INK)
        root.option_add("*Text.insertBackground", INK)
        root.option_add("*Listbox.background", LIGHT)
        root.option_add("*Listbox.foreground", INK)
        root.option_add("*TCombobox*Listbox.background", LIGHT)
        root.option_add("*TCombobox*Listbox.foreground", INK)
        root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        root.option_add("*TCombobox*Listbox.selectForeground", INK)
        root.option_add("*Menu.activeBackground", "#294965")
        root.option_add("*Menu.activeForeground", INK)
        root.option_add("*Menu.disabledForeground", MUTED)
        root.option_add("*Menu.selectColor", "#65a9dc")
        style.configure("TCombobox", fieldbackground=LIGHT, foreground=INK, arrowcolor=INK)
        style.map("TCombobox", fieldbackground=[("readonly", LIGHT)],
                  foreground=[("readonly", INK)], selectbackground=[("readonly", ACCENT)],
                  selectforeground=[("readonly", INK)])
        self.history_cursor = None
        self.context_rows = {}
        self.message_widths = {}
        self.quote_widths = {}
        self.history_width = 0
        self.draft_quotes = {}
        self.next_quote_id = 0
        self.resize_compose_job = None
        self.quote = ""
        self.attachments = ()
        self.source_seq = 0
        family, size = load_appearance(connection) or (FONT, 12)
        self.font_family = tk.StringVar(value=family)
        self.font_size = tk.StringVar(value=str(size))
        self.fonts = {
            "body": tkfont.Font(root, family=family, size=size),
            "strong": tkfont.Font(root, family=family, size=size, weight="bold"),
            "heading": tkfont.Font(root, family=family, size=size + 1, weight="bold"),
            "name": tkfont.Font(root, family=family, size=max(9, size - 2), weight="bold"),
        }
        shared_table_style(root, self.fonts["strong"])
        style.configure("Title.TLabel", background=SURFACE, foreground=INK,
                        font=(FONT, 17, "bold"))
        style.configure("Body.TLabel", background=SURFACE, foreground=MUTED,
                        font=(FONT, 9))
        style.configure("Send.TButton", font=(FONT, 10, "bold"), padding=(12, 7),
                        background=ACCENT, foreground="#ffffff")
        dark_interactions(style)

        panel = ttk.Frame(root, padding=(24, 14, 24, 12), style="Chat.TFrame")
        panel.grid(sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(2, weight=1)

        header = ttk.Frame(panel, style="Chat.TFrame")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ttk.Label(header, text="续川 DS", style="Title.TLabel").pack(side="left")
        published, publication_message = release_integrity()
        panel_title = f"v{config.VERSION} · 包校验通过" if published else f"v{config.VERSION} · 未发布！"
        guidance_root = config.DATABASE.parent
        startup_report = guidance.integrity(
            guidance_root, config.VERSION, guidance.approved_snapshots(guidance.active(connection)))
        package_matches = any(
            row["target"] == guidance.RUNTIME_PACKAGE
            and row["file"] == guidance.RUNTIME_DIRECTORY + "/"
            and row["status"] == "一致"
            for row in startup_report[0]
        )
        if published and not package_matches:
            panel_title = f"v{config.VERSION} · 程序包校验未通过"
            publication_message = "程序包校验未通过，请查看文件完整性明细。"
        self.release_verified = published and package_matches
        self.release_message = publication_message
        ttk.Label(header, text=panel_title,
                  foreground=("#a9e7b7" if self.release_verified else "#ffb17f"),
                  background=SURFACE).pack(side="left", padx=12)
        ttk.Label(panel, text=publication_message, wraplength=800, style="Muted.TLabel").grid(
            row=6, column=0, sticky="ew", pady=(6, 0))
        format_issues = format_folder_conflicts(config.DATABASE.parent)
        if format_issues:
            detail = "\n".join(f"{name} · {reason}" for name, reason in format_issues.items())
            ttk.Label(panel, text="格式参考冲突（本轮发送将跳过）\n" + detail,
                      wraplength=800, style="Muted.TLabel").grid(row=7, column=0, sticky="ew")
        ttk.Button(header, text="报告问题", command=self.report_problem).pack(side="right", padx=(8, 0))
        ttk.Button(header, text="设置", command=self.toggle_settings).pack(side="right", padx=(8, 0))
        backups = ttk.Menubutton(header, text="备份")
        backup_menu = tk.Menu(backups, tearoff=False)
        backup_menu.add_command(label="立即备份（手动）", command=self.backup_now)
        backup_menu.add_command(label="自动备份保留设置…", command=self.edit_retention)
        backup_menu.add_command(label="整理数据库…", command=self.vacuum_now)
        backup_menu.add_command(label="导出备份…", command=self.export_backup)
        backup_menu.add_command(label="打开备份目录", command=self.open_backups)
        backup_menu.add_command(label="从备份恢复…", command=self.request_restore)
        backups.configure(menu=backup_menu)
        backups.pack(side="right", padx=(8, 0))
        self.reasoning_effort = tk.StringVar(value=reasoning_preference(connection)["value"])
        self.web_lookup = tk.BooleanVar(value=False)
        self.local_access = tk.BooleanVar(value=False)
        ttk.Button(header, text="自动笔记", command=self.show_notes).pack(side="right", padx=(8, 0))
        ttk.Button(header, text="长期记忆", command=self.edit_memory).pack(side="right")
        ttk.Button(header, text="记忆审批", command=self.show_memory_approval).pack(side="right", padx=(6, 0))

        settings = ttk.Frame(panel, padding=(0, 5))
        settings.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        self.settings = settings
        settings.columnconfigure(1, weight=1)
        ttk.Label(settings, text="API key").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.key = ttk.Entry(settings, show="*")
        self.pinyin.attach(self.key)
        self.key.grid(row=0, column=1, sticky="ew")
        self.key.insert(0, os.environ.get("DEEPSEEK_API_KEY", ""))
        reasoning_controls = ttk.Frame(settings)
        reasoning_controls.grid(row=0, column=2, padx=(8, 0), sticky="w")
        ttk.Label(reasoning_controls, text="推理强度").pack(side="left", padx=(0, 5))
        effort_menu = ttk.Combobox(reasoning_controls, textvariable=self.reasoning_effort,
                                   values=REASONING_EFFORT_OPTIONS, state="readonly", width=7)
        effort_menu.pack(side="left")
        self.reasoning_status = tk.StringVar(value=reasoning_display(reasoning_preference(connection)))
        ttk.Label(settings, textvariable=self.reasoning_status, wraplength=620).grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(6, 0))
        effort_menu.bind("<<ComboboxSelected>>", self.save_reasoning_preference)
        ttk.Label(settings, text="当前进度").grid(row=1, column=0, sticky="w", padx=(0, 10), pady=(8, 0))
        self.progress = ttk.Entry(settings)
        self.pinyin.attach(self.progress)
        self.progress.grid(row=1, column=1, sticky="ew", pady=(8, 0))
        self.progress.insert(0, task_progress(connection) or "")
        ttk.Button(settings, text="保存进度", command=self.update_progress).grid(
            row=1, column=2, padx=(8, 0), pady=(8, 0)
        )

        ttk.Label(settings, text="聊天字体").grid(row=2, column=0, sticky="w", pady=(8, 0))
        appearance = ttk.Frame(settings)
        appearance.grid(row=2, column=1, columnspan=2, sticky="ew", pady=(8, 0))
        families = sorted({name for name in tkfont.families(root) if not name.startswith("@")} | {family})
        family_menu = ttk.Combobox(appearance, textvariable=self.font_family,
                                   values=families, state="readonly", width=20)
        family_menu.pack(side="left")
        family_menu.bind("<<ComboboxSelected>>", self.apply_appearance)
        size_menu = ttk.Combobox(appearance, textvariable=self.font_size,
                                 values=tuple(range(10, 25)), state="readonly", width=4)
        size_menu.pack(side="left", padx=(8, 0))
        size_menu.bind("<<ComboboxSelected>>", self.apply_appearance)

        ttk.Button(settings, text="需求单", command=self.show_requirements).grid(row=3, column=1, sticky="w", pady=(8, 0))
        ttk.Button(settings, text="程序日志", command=self.show_program_log).grid(
            row=3, column=2, sticky="e", pady=(6, 0)
        )
        ttk.Button(settings, text="对话与今日用量", command=self.show_desktop_limits).grid(
            row=4, column=1, sticky="w", pady=(6, 0)
        )
        guide_row = ttk.Frame(settings)
        guide_row.grid(row=6, column=0, columnspan=3, sticky="w")
        ttk.Checkbutton(guide_row, text="本轮加载提交指引", variable=self.guidance_enabled).pack(side="left")
        ttk.Button(guide_row, text="管理提交指引", command=self.manage_guidance).pack(side="left", padx=8)
        self.integrity_notice = tk.StringVar(value="")
        ttk.Label(panel, textvariable=self.integrity_notice, wraplength=800).grid(row=8, column=0, sticky="ew")
        try:
            # A104: record disk candidates at start so the pending state survives a restart.
            guidance.discover(connection, guidance_root)
        except (OSError, sqlite3.Error) as error:
            record_local_problem(connection, "guidance_discovery_failed", f"启动时记录待审候选失败：{error}")
        guidance.event(connection, "startup", "启动完整性核对",
                       json.dumps(guidance.summary(startup_report), ensure_ascii=False))
        self.show_integrity_notice(tuple(row["file"] for row in startup_report[0] if row["status"] == "不一致"))
        if self.key.get():
            settings.grid_remove()

        viewport = ttk.Frame(panel, style="Chat.TFrame")
        viewport.grid(row=2, column=0, sticky="nsew", pady=(0, 10))
        viewport.columnconfigure(0, weight=1)
        viewport.rowconfigure(1, weight=1)
        self.history = tk.Text(
            viewport, wrap="word", undo=False, state="disabled",
            background=SURFACE, foreground=INK, highlightthickness=0, borderwidth=0,
            padx=12, pady=9, font=self.fonts["body"], selectbackground=ACCENT,
            selectforeground=INK, exportselection=False, spacing2=3,
        )
        self.history.grid(row=1, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(viewport, orient="vertical", command=self.history.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        self.history_scrollbar = scroll
        self.has_older = False
        self.history.configure(yscrollcommand=self.update_history_scroll)
        self.history.tag_configure("peer", background=PEER_BUBBLE, spacing1=2, spacing3=2,
                                   lmargincolor=SURFACE, rmargincolor=SURFACE)
        self.history.tag_configure("user", background=USER_BUBBLE, justify="right", spacing1=2, spacing3=2,
                                   lmargincolor=SURFACE, rmargincolor=SURFACE)
        self.history.tag_configure("peer_name", foreground="#a6dfef", font=self.fonts["name"], spacing1=9)
        self.history.tag_configure("user_name", foreground="#a9e7b7", font=self.fonts["name"],
                                   justify="right", spacing1=9)
        self.history.tag_configure("heading", font=self.fonts["heading"], spacing1=4)
        self.history.tag_configure("strong", font=self.fonts["strong"])
        self.history.tag_configure("action", foreground="#91d8df", underline=True)
        self.history.tag_configure("program_status", foreground="#a9c7e1",
                                   background="#203343", font=self.fonts["name"], spacing1=3, spacing3=3)
        self.history.tag_configure("quote_header", foreground="#a7e1df", background="#253b53",
                                   spacing1=5, font=self.fonts["name"])
        self.history.tag_configure("quote_body", foreground=INK, background="#253b53", spacing3=4)
        self.history.tag_configure("context_old", foreground="#a4b5c9")
        self.history.tag_configure("context_partial", foreground="#f1cd8e")
        self.history.tag_configure("context_current", foreground=INK)
        self.history.tag_configure("context_key", foreground="#a4b5c9", font=self.fonts["name"])
        self.history.tag_configure("gap", spacing3=8, font=self.fonts["name"])
        self.history.tag_raise("sel")
        self.history.bind("<Configure>", self.adjust_margins)
        self.history.bind("<MouseWheel>", self.maybe_load_older)
        self.history.bind("<Button-4>", self.maybe_load_older)
        self.history.bind("<<Selection>>", self.update_quote_button)
        self.history.bind("<ButtonRelease-1>", self.update_quote_button, add="+")
        self.older_button = ttk.Button(viewport, text="加载更早的消息", command=self.load_older)
        self.older_button.grid(row=0, column=0, pady=(0, 6))
        self.older_button.grid_remove()
        ttk.Label(viewport, text="亮色：近期原文　·　灰色：不纳入近期上下文　·　琥珀色：仅纳入开头",
                  style="Body.TLabel").grid(row=2, column=0, sticky="w", pady=(4, 0))

        composer = tk.Frame(panel, bg=LIGHT, padx=12, pady=9,
                            highlightthickness=1, highlightbackground="#425772")
        composer.grid(row=3, column=0, sticky="ew")
        composer.columnconfigure(0, weight=1)
        self.draft_context = tk.StringVar()
        self.draft_frame = ttk.Frame(composer)
        self.draft_frame.grid(row=1, column=0, sticky="ew", pady=(0, 5))
        self.draft_frame.columnconfigure(0, weight=1)
        ttk.Label(self.draft_frame, textvariable=self.draft_context, wraplength=290).grid(
            row=0, column=0, sticky="w"
        )
        ttk.Button(self.draft_frame, text="清除附件", command=self.clear_attachments).grid(row=0, column=2)
        self.attachment_notice = ttk.Label(
            self.draft_frame, text=ATTACHMENT_NOTICE, wraplength=475, style="Body.TLabel"
        )
        self.draft_frame.grid_remove()
        self.tool_options = ttk.Frame(composer, style="Chat.TFrame")
        self.tool_options.grid(row=0, column=0, sticky="ew", pady=(0, 5))
        self.tool_options.columnconfigure(1, weight=1)
        self.search_label = ttk.Label(self.tool_options, text="公开搜索词（发送即确认）")
        self.search_entry = ttk.Entry(self.tool_options)
        self.pinyin.attach(self.search_entry)
        self.search_label.grid(row=0, column=0, padx=(0, 8), sticky="w")
        self.search_entry.grid(row=0, column=1, sticky="ew")
        self.search_entry.bind("<Control-Return>", self.send_shortcut)
        self.material_directory = None
        self.directory_button = ttk.Button(self.tool_options, text="选择资料目录…", command=self.choose_material_directory)
        self.directory_label = ttk.Label(self.tool_options, text="未选择资料目录", wraplength=440)
        self.directory_button.grid(row=1, column=0, padx=(0, 8), sticky="w")
        self.directory_label.grid(row=1, column=1, sticky="w")
        self.refresh_tool_options()

        self.compose = DarkScrolledText(
            composer, wrap="word", height=2, padx=8, pady=5, relief="flat",
            background=LIGHT, foreground=INK, font=self.fonts["body"], undo=True,
            insertbackground=INK, selectbackground=ACCENT
        )
        self.compose.grid(row=2, column=0, sticky="ew")
        self.compose.bind("<Control-Return>", self.send_shortcut)
        self.compose.bind("<<Modified>>", self.compose_modified, add="+")
        self.compose.bind("<Configure>", self.schedule_compose_resize, add="+")
        self.compose.bind("<Button-1>", place_editor_caret, add="+")
        self.pinyin.attach(self.compose)

        footer = ttk.Frame(composer, style="Chat.TFrame")
        footer.grid(row=3, column=0, sticky="ew", pady=(5, 0))
        footer.columnconfigure(0, weight=1)
        # A96: the startup verification result is shown only in the fixed status area (panel row 6);
        # the line under the input box keeps the send hint alone.
        self.status = tk.StringVar(value="发送时，消息、近期对话、长期记忆和进度会发给 DeepSeek。")
        ttk.Label(footer, textvariable=self.status, wraplength=480, style="Body.TLabel").grid(
            row=1, column=0, columnspan=5, sticky="w"
        )
        self.audit_notice = tk.StringVar()
        self.archive_warning = tk.StringVar()
        for row, variable in enumerate((self.audit_notice, self.archive_warning), start=2):
            label = ttk.Label(footer, textvariable=variable, wraplength=480, style="Body.TLabel")
            label.grid(row=row, column=0, columnspan=5, sticky="w")
            label.grid_remove()
            variable.trace_add("write", lambda *_args, label=label, variable=variable:
                               label.grid() if variable.get() else label.grid_remove())
        ttk.Checkbutton(footer, text="联网查资料", variable=self.web_lookup, command=self.describe_web_lookup).grid(
            row=0, column=1, padx=(6, 10)
        )
        ttk.Checkbutton(footer, text="检索本机资料", variable=self.local_access,
                        command=self.describe_local_access).grid(row=0, column=2, padx=(0, 8))
        self.send_button = ttk.Button(footer, text="发送 ↑", command=self.send, style="Send.TButton")
        self.attach_button = ttk.Button(footer, text="＋ 附件", command=self.choose_attachments)
        self.attach_button.grid(row=0, column=3, padx=(0, 8))
        self.send_button.grid(row=0, column=4, sticky="e")
        self.selection_button = ttk.Button(footer, text="引用追问", command=self.quote_selection)
        self.selection_button.grid(row=0, column=0, sticky="w")
        self.selection_button.grid_remove()

        self.load_recent()
        self.compose.focus_set()
        self.schedule_backup()

    def close(self):
        if (self.pending_backup is not None or self.backup_owed) and not self.flush_backup():
            if not messagebox.askyesno("续川", "自动备份失败，仍要关闭吗？", parent=self.root):
                return
        self.root.destroy()
