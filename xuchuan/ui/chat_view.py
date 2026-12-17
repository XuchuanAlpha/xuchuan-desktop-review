"""Desktop user-interface components."""

from pathlib import Path
from tkinter import filedialog
from tkinter import ttk
from xuchuan import config
from xuchuan import errors as _errors
from xuchuan.ui import strings_zh as _sz
from xuchuan.agent.context import INLINE_QUOTES
from xuchuan.agent.context import QUOTE_LABELS
from xuchuan.agent.context import format_inline_quote
from xuchuan.agent.context import readable_message
from xuchuan.agent.context import recent_history
from xuchuan.domain.outputs import delivery_reply_ids
from xuchuan.domain.outputs import output_item_label
from xuchuan.domain.outputs import output_turn_counts
from xuchuan.domain.settings import desktop_limits
from xuchuan.domain.settings import save_appearance
from xuchuan.domain.submissions import REQUIREMENTS_WARNING_PREFIX
from xuchuan.domain.turns import fetch_history_page
from xuchuan.domain.turns import has_earlier_conversation
from xuchuan.domain.turns import reply_integrity_mismatch
from xuchuan.storage import stored_values as _sv
from xuchuan.shared import AttachmentError
from xuchuan.tools.local_files import DATA_EXTENSIONS
from xuchuan.tools.local_files import DOCUMENT_EXTENSIONS
from xuchuan.tools.local_files import IMAGE_EXTENSIONS
from xuchuan.tools.local_files import attachment_spec
from xuchuan.tools.local_files import metadata_only
from xuchuan.ui.theme import INK
from xuchuan.ui.theme import SURFACE
import re
import sqlite3
import tkinter as tk

PAGE_SIZE = 40

def merge_draft_quotes(text, quotes):
    pieces = []
    position = 0
    for placement in sorted(quotes, key=lambda item: item[0]):
        offset, _, quote, *speaker = placement
        offset = max(position, min(len(text), offset))
        pieces.append(text[position:offset])
        if pieces[-1] and not pieces[-1].endswith("\n"):
            pieces.append("\n")
        pieces.append(format_inline_quote(quote, speaker[0] if speaker else "续川"))
        position = offset
    pieces.append(text[position:])
    return "".join(pieces).strip()

def chat_block_margins(width, measured, user):
    edge = 9
    limit = int(width * (0.68 if user else 0.72))
    body = max(1, min(max(100, measured + 24), max(1, limit), width - 2 * edge))
    far = max(edge, width - body - edge)
    return (far, edge) if user else (edge, far)

def block_tag_geometry(left, right):
    return {"lmargin1": left, "lmargin2": left, "rmargin": right,
            "lmargincolor": SURFACE, "rmargincolor": SURFACE}

def chat_parts(message):
    position = 0
    for quote in INLINE_QUOTES.finditer(message):
        if quote.start() > position:
            body = message[position:quote.start()].strip("\n")
            if body:
                yield "正文", body, None
        yield "引用", quote[2], quote[1]
        position = quote.end()
    if position < len(message):
        tail = message[position:].strip("\n")
        if tail:
            yield "正文", tail, None

def paired_chat_parts(message):
    parts = list(chat_parts(message))
    last_quote = None
    number = 0
    for index, (kind, body, speaker) in enumerate(parts):
        if kind == "引用":
            number += 1
            last_quote = number
            answered = (index + 1 < len(parts) and parts[index + 1][0] == "正文"
                        and bool(parts[index + 1][1].strip()))
            yield kind, body, number, answered, speaker
        else:
            yield kind, body, last_quote, bool(body.strip()), None
            if body.strip():
                last_quote = None

def saved_question(question, quote, attachments, quote_speaker="续川"):
    parts = []
    if quote:
        parts.append(format_inline_quote(quote, quote_speaker).rstrip("\n"))
    if attachments:
        parts.append("附件：" + "、".join(path.name for path in attachments))
    parts.append(question)
    return "\n\n".join(parts)

def history_page(connection, before=None):
    return fetch_history_page(connection, before, PAGE_SIZE)

SOURCE_HEADING = re.compile(
    r"^(?:[一二三四五六七八九十]+[、.．]|\d+[、.．)）])?\s*"
    r"[《【]?(?:出处|来源|引用来源|引用|参考资料|参考文献|参考链接|Sources|References|Citations)"
    r"[》】]?\s*[:：]?$",
    re.IGNORECASE,
)

HEADING_MARKER = re.compile(r"^#{1,6}\s+")

FENCE = re.compile(r"^\s*(?:```|~~~)")

def split_sources(message):
    """Separate display-only citation blocks; the saved reply stays intact."""
    body, sources = [], []
    collecting = False
    in_code = False
    for raw in message.split("\n"):
        line = raw.strip()
        if FENCE.match(line):
            in_code = not in_code
            (sources if collecting else body).append(raw)
            continue
        heading = HEADING_MARKER.sub("", line).replace("**", "").strip()
        if not in_code and SOURCE_HEADING.fullmatch(heading):
            collecting = True
            if sources and sources[-1]:
                sources.append("")
        elif not in_code and (
            line.startswith("联网记录：")
            or HEADING_MARKER.match(line)
            or re.match(r"^[一二三四五六七八九十]+[、．]", heading)
        ):
            collecting = False
        (sources if collecting else body).append(raw)
    if not any(line.strip() and not SOURCE_HEADING.fullmatch(
        HEADING_MARKER.sub("", line.strip()).replace("**", "").strip()
    ) for line in sources):
        return message, ""
    return "\n".join(body).strip(), "\n".join(sources).strip()

def message_segments(message, markdown):
    """Yield display text and a style. Messages cannot create widgets."""
    in_code = False
    for index, line in enumerate(message.split("\n")):
        if index:
            yield "\n", ""
        if FENCE.match(line):
            in_code = not in_code
        if markdown and not in_code and HEADING_MARKER.match(line):
            yield HEADING_MARKER.sub("", line), "heading"
        elif markdown and not in_code:
            for part_index, part in enumerate(re.split(r"\*\*([^*]+)\*\*", line)):
                yield part, "strong" if part_index % 2 else ""
        else:
            yield line, ""

ATTACHMENT_NOTICE = (
    "发送即授权将所选文件上传到 DeepSeek 服务器。程序申请 1 小时有效期。"
    "聊天和备份保留文件名、提问和回复，原文件不写入本地库。"
)

def display_local_record(body, text):
    """Bound physical line length without changing the stored evidence."""
    body.configure(state="normal")
    body.delete("1.0", "end")
    display = "\n".join(
        line[index:index + 512]
        for line in text.split("\n") for index in range(0, max(1, len(line)), 512)
    )
    for index in range(0, len(display), 32768):
        body.insert("end", display[index:index + 32768])
    body.configure(state="disabled")

class ChatViewMixin:
    def add_history_page(self, records, prepend=False):
        if prepend:
            self.history.mark_set("old_view", self.history.index("@0,0"))
            self.history.mark_gravity("old_view", "right")
        self.history.configure(state="normal")
        self.history.mark_set("write", "1.0" if prepend else "end-1c")
        self.history.mark_gravity("write", "right")
        for row_id, speaker, message, reasoning, program_status in records:
            self.insert_message(speaker, readable_message(speaker, message), reasoning, row_id, program_status)
        self.history.configure(state="disabled")
        if records:
            self.history_cursor = records[0][0]
        self.has_older = bool(self.history_cursor is not None and has_earlier_conversation(self.connection, self.history_cursor))
        if prepend:
            self.history.yview("old_view")
            self.history.mark_unset("old_view")
        else:
            self.history.see("end")
        self.update_history_scroll(*self.history.yview())
        self.refresh_context_colors()

    def load_recent(self):
        self.add_history_page(history_page(self.connection))

    def load_older(self):
        if self.history_cursor is not None:
            records = history_page(self.connection, self.history_cursor)
            if records:
                self.add_history_page(records, prepend=True)
            else:
                self.has_older = False
                self.older_button.grid_remove()

    def update_history_scroll(self, first, last):
        self.history_scrollbar.set(first, last)
        if not hasattr(self, "older_button"):
            return
        visible = self.has_older and float(first) <= 0.001
        if visible and not self.older_button.winfo_manager():
            self.older_button.grid()
        elif not visible and self.older_button.winfo_manager():
            self.older_button.grid_remove()

    def maybe_load_older(self, event):
        if (event.num == 4 or getattr(event, "delta", 0) > 0) and (
            self.history.yview()[0] <= 0.001 and self.has_older
        ):
            self.load_older()
            return "break"
        return None

    def adjust_margins(self, event):
        self.history_width = max(1, event.width - 24)
        self.history.tag_configure("action", lmargin1=9, lmargin2=9, rmargin=9)
        self.history.tag_configure("program_status", lmargin1=10, lmargin2=10,
                                   rmargin=max(9, int(self.history_width * .20)))
        for row_id in self.message_widths:
            self.layout_message(row_id)

    def layout_message(self, row_id):
        user, sample = self.message_widths[row_id]
        width = self.history_width or max(1, self.history.winfo_width() - 24)
        # Estimate width from the visible text without creating a widget for each message.
        measured = max((self.fonts["body"].measure(line[:220]) for line in sample), default=0)
        left, right = chat_block_margins(width, measured, user)
        for tag in (f"width_{row_id}", f"name_width_{row_id}"):
            self.history.tag_configure(tag, **block_tag_geometry(left, right))
        for number, quote in self.quote_widths.get(row_id, ()):
            measured_quote = max(
                (self.fonts["body"].measure(line[:220]) for line in quote.splitlines()), default=0
            )
            heading = f"▏引用 {number} · 续川 DS 说"
            measured_quote = max(measured_quote, self.fonts["name"].measure(heading) + 16)
            side_left, side_right = chat_block_margins(width, measured_quote, user)
            # Anchor the body and each quote independently to the speaker's edge.
            self.history.tag_configure(f"quote_width_{row_id}_{number}", justify="left",
                                       **block_tag_geometry(side_left, side_right))

    def apply_appearance(self, event=None):
        size = int(self.font_size.get())
        family = self.font_family.get()
        try:
            save_appearance(self.connection, family, size)
        except sqlite3.Error:
            self.status.set("字体设置保存失败。")
            return
        for role, font in self.fonts.items():
            offset = 1 if role == "heading" else -2 if role == "name" else 0
            font.configure(family=family, size=max(9, size + offset))
        for row_id in self.message_widths:
            self.layout_message(row_id)
        self.schedule_compose_resize()
        self.schedule_backup()

    def append(self, speaker, message, reasoning=None, row_id=None, program_status=None):
        self.history.configure(state="normal")
        self.history.mark_set("write", "end-1c")
        self.history.mark_gravity("write", "right")
        self.insert_message(speaker, message, reasoning, row_id, program_status)
        self.history.configure(state="disabled")
        self.history.see("end")

    def insert_action(self, label, callback):
        self.source_seq += 1
        tag = f"action_{self.source_seq}"
        self.history.insert("write", label + "\n", ("action", tag))
        self.history.tag_bind(tag, "<Enter>", lambda event: self.history.configure(cursor="hand2"))
        self.history.tag_bind(tag, "<Leave>", lambda event: self.history.configure(cursor="xterm"))
        self.history.tag_bind(tag, "<Button-1>", lambda event: callback())

    def pending_program_record(self, counts):
        lines = [f"  {output_item_label(kind, number, counts)} · {decision}"
                 for kind, number, decision in counts.get("记录", ())
                 if decision in {"待确认", "待审批"}]
        if not lines:
            return ""
        return "\n".join([f"程序记录 · 当前待人工决定 {counts['待人工决定']} 项", *lines]) + "\n"

    def refresh_pending_program_records(self, kind, number):
        for (reply_id,) in delivery_reply_ids(self.connection, kind, number):
            tag = f"program_pending_{reply_id}"
            indices = self.history.tag_ranges(tag)
            if indices:
                value = self.pending_program_record(output_turn_counts(self.connection, reply_id))
                previous_state = self.history.cget("state")
                self.history.configure(state="normal")
                try:
                    self.history.replace(indices[0], indices[-1], value, ("program_status", tag))
                finally:
                    self.history.configure(state=previous_state)

    def insert_program_record(self, record, row_id):
        counts = output_turn_counts(self.connection, row_id) if row_id is not None else {}
        pending = self.pending_program_record(counts)
        if pending:
            self.history.insert("write", pending, ("program_status", f"program_pending_{row_id}"))
        tag = f"program_record_{self.source_seq + 1}"
        error_prefixes = (REQUIREMENTS_WARNING_PREFIX, "程序记录 · 回执异常：",
                          "程序记录 · 外发审计异常：", "程序记录 · 完整性核对：不一致",
                          "程序记录 · 格式参考冲突：")
        def _verify_mismatch(line):
            if not line.startswith("程序记录 · 校验工具："):
                return False
            parts = line.split(" · ")
            mismatch = "不一致"
            if len(parts) >= 3 and mismatch in parts[2].split("、"):
                return True
            if (len(parts) >= 4 and parts[3].startswith(_sv.SV_GUIDANCE_LOG_06)
                    and mismatch in parts[3].removeprefix(_sv.SV_GUIDANCE_LOG_06).split("、")):
                return True
            return False

        diagnostics = record.splitlines()
        automatic = any(
            line.startswith(error_prefixes)
            or _verify_mismatch(line)
            or bool(re.fullmatch(r"  [0-9]+\. [a-z_]+：失败", line))
            for line in diagnostics
        )
        if row_id is not None:
            state = reply_integrity_mismatch(self.connection, row_id)
            automatic |= bool(counts.get("异常") or counts.get("未受理") or (state and state[0]))
        self.history.tag_configure(tag, elide=not automatic)

        def toggle():
            hidden = self.root.tk.getboolean(self.history.tag_cget(tag, "elide"))
            self.history.tag_configure(tag, elide=not hidden)
            return "break"

        self.insert_action("程序记录 · 点击展开／收起", toggle)
        self.history.insert("write", record + "\n", ("program_status", tag))

    def insert_message(self, speaker, message, reasoning, row_id=None, program_status=None):
        is_user = speaker == "你"
        style = "user" if is_user else "peer"
        context_tag = f"context_row_{row_id}" if row_id is not None else ""
        if context_tag:
            self.context_rows[row_id] = context_tag
        body_width = (f"width_{row_id}",) if row_id is not None else ()
        name_width = (f"name_width_{row_id}",) if row_id is not None else ()
        body_tags = (style,) + body_width + ((context_tag,) if context_tag else ())
        name_tags = (style + "_name",) + name_width
        quote_context = f"quote_row_{row_id}" if context_tag else ""
        body, sources = (message, "") if is_user else split_sources(message)
        self.history.insert("write", speaker + "\n", name_tags)
        parts = list(paired_chat_parts(body)) if is_user else [("正文", body, None, False, None)]
        pick_tags = body_tags + (("quote_pick_user" if is_user else "quote_pick_peer"),)
        if row_id is not None:
            width_sample = [line for kind, text, _, _, _ in parts if kind == "正文" for line in text.splitlines()]
            longest = sorted(width_sample, key=len, reverse=True)[:8]
            self.message_widths[row_id] = (is_user, [speaker, *longest])
            self.quote_widths[row_id] = [(number, piece) for kind, piece, number, _, _ in parts if kind == "引用"]
            self.layout_message(row_id)
        if body:
            for kind, part, number, answered, author in parts:
                if not part:
                    continue
                if kind == "引用":
                    extra = (quote_context,) if quote_context else ()
                    quote_width = (f"quote_width_{row_id}_{number}",) if row_id is not None else ()
                    self.history.insert("write", f"▏引用 {number} · {QUOTE_LABELS[author]}\n",
                                        extra + ("quote_header",) + quote_width)
                    self.history.insert("write", part + "\n", extra + ("quote_body",) + quote_width)
                    continue
                for text, emphasis in message_segments(part, markdown=not is_user):
                    self.history.insert("write", text, pick_tags + ((emphasis,) if emphasis else ()))
                self.history.insert("write", "\n", pick_tags)
        if reasoning:
            self.insert_action("查看思考", lambda: self.show_reasoning(reasoning))
        if program_status:
            program_lines, program_sources = split_sources(program_status)
            self.insert_program_record(program_lines, row_id)
            if program_sources:
                sources = "\n\n".join(part for part in (sources, program_sources) if part)
        if sources:
            tag = f"sources_{self.source_seq + 1}"
            self.history.tag_configure(tag, elide=True)

            def toggle():
                hidden = bool(self.root.tk.getboolean(self.history.tag_cget(tag, "elide")))
                self.history.tag_configure(tag, elide=not hidden)
                return "break"

            self.insert_action("出处 · 点击展开／收起", toggle)
            for text, emphasis in message_segments(sources, markdown=True):
                self.history.insert("write", text, body_tags + (tag,) + ((emphasis,) if emphasis else ()))
            self.history.insert("write", "\n", body_tags + (tag,))
        self.history.insert("write", "\n", ("gap",))

    def refresh_context_colors(self):
        count, budget, _ = desktop_limits(self.connection)
        recent, _ = recent_history(self.connection, count, budget, self.key.get().strip())
        active = {row_id: cut for row_id, _, _, cut in recent}
        for row_id, tag in self.context_rows.items():
            old = row_id not in active
            color = "#a4b5c9" if old else "#f1cd8e" if active[row_id] else INK
            self.history.tag_configure(tag, foreground=color)
            quote_tag = f"quote_row_{row_id}"
            self.history.tag_configure(quote_tag, foreground="#bac4ce" if old else "")
            self.history.tag_raise(quote_tag)
        self.history.tag_raise("sel")

class ComposeMixin:
    def compose_modified(self, event=None):
        if self.compose.edit_modified():
            self.compose.edit_modified(False)
            self.schedule_compose_resize()

    def schedule_compose_resize(self, event=None):
        if self.resize_compose_job is None:
            self.resize_compose_job = self.root.after_idle(self.resize_compose)

    def resize_compose(self):
        try:
            count = int(self.compose.tk.call(
                self.compose._w, "count", "-update", "-displaylines", "1.0", "end"
            ))
            height = max(2, min(11, count))
            if int(self.compose.cget("height")) != height:
                self.compose.configure(height=height)
        except tk.TclError:
            pass
        finally:
            self.resize_compose_job = None

    def draft_quote_positions(self):
        placements = []
        for kind, widget, index in self.compose.dump("1.0", "end", window=True):
            if kind == "window" and widget in self.draft_quotes:
                number, piece, speaker, _ = self.draft_quotes[widget]
                placements.append((len(self.compose.get("1.0", index)), number, piece, speaker))
        return placements

    def remove_draft_quote(self, widget):
        if str(self.compose.cget("state")) != "normal":
            return
        for kind, name, index in self.compose.dump("1.0", "end", window=True):
            if kind == "window" and name == str(widget):
                end = self.compose.index(f"{index}+1c")
                if (self.compose.compare(index, "==", f"{index} linestart")
                        and self.compose.compare(end, "==", f"{index} lineend")
                        and self.compose.compare(end, "<", "end-1c")):
                    end = self.compose.index(f"{end}+1c")
                self.compose.delete(index, end)
                break
        self.draft_quotes.pop(str(widget), None)
        if widget.winfo_exists():
            widget.destroy()
        self.schedule_compose_resize()
        self.compose.focus_set()

    def clear_draft_quotes(self):
        for _, _, _, widget in self.draft_quotes.values():
            if widget.winfo_exists():
                widget.destroy()
        self.draft_quotes.clear()

    def selected_quote(self):
        ranges = self.history.tag_ranges("sel")
        if len(ranges) != 2:
            return []
        start, end = ranges
        snippets = []
        for tag, speaker in (("quote_pick_user", "用户"), ("quote_pick_peer", "续川")):
            boundaries = self.history.tag_ranges(tag)
            for first, last in zip(boundaries[::2], boundaries[1::2]):
                if self.history.compare(last, "<=", start):
                    continue
                if self.history.compare(first, ">=", end):
                    break
                left = start if self.history.compare(first, "<", start) else first
                right = end if self.history.compare(last, ">", end) else last
                piece = self.history.tk.call(self.history._w, "get", "-displaychars", left, right).strip()
                if piece:
                    location = tuple(int(part) for part in str(left).split("."))
                    snippets.append((location, speaker, piece))
        return [(speaker, piece) for _, speaker, piece in sorted(snippets)]

    def update_quote_button(self, event=None):
        if self.selected_quote():
            self.selection_button.grid()
        else:
            self.selection_button.grid_remove()

    def quote_selection(self):
        if self.send_button.instate(["disabled"]):
            return
        pieces = self.selected_quote()
        if pieces:
            for speaker, piece in pieces:
                self.insert_draft_quote(piece, speaker)
            self.history.tag_remove("sel", "1.0", "end")
            self.selection_button.grid_remove()

    def insert_draft_quote(self, piece, speaker="续川"):
        self.next_quote_id += 1
        row = tk.Frame(self.compose, background="#20384b")
        tk.Frame(row, background="#65a9dc", width=4).pack(side="left", fill="y")
        preview = " ".join(piece.split())
        text = f"引用 {self.next_quote_id} · {QUOTE_LABELS[speaker]}：{preview[:100]}" + ("…" if len(preview) > 100 else "")
        tk.Label(row, text=text, anchor="w", justify="left", background="#20384b",
                 foreground=INK, wraplength=310).pack(side="left", padx=8, pady=3)
        ttk.Button(row, text="×", width=3,
                   command=lambda: self.remove_draft_quote(row)).pack(side="left")
        self.draft_quotes[str(row)] = (self.next_quote_id, piece, speaker, row)
        self.compose.edit_separator()
        if self.compose.compare("insert", "!=", "insert linestart"):
            self.compose.insert("insert", "\n")
        index = self.compose.index("insert")
        self.compose.window_create(index, window=row)
        self.compose.mark_set("insert", f"{index}+1c")
        self.compose.insert("insert", "\n")
        self.compose.edit_separator()
        self.compose.see("insert")
        self.compose.focus_set()
        self.schedule_compose_resize()

    def refresh_tool_options(self):
        for enabled, widgets in (
            (self.web_lookup.get(), (self.search_label, self.search_entry)),
            (self.local_access.get(), (self.directory_button, self.directory_label)),
        ):
            for widget in widgets:
                widget.grid() if enabled else widget.grid_remove()
        if self.web_lookup.get() or self.local_access.get():
            self.tool_options.grid()
        else:
            self.tool_options.grid_remove()

    def describe_web_lookup(self):
        self.refresh_tool_options()
        if self.web_lookup.get():
            self.status.set("仅发送「公开搜索词」中的原文。留空时按普通聊天处理。")

    def describe_local_access(self):
        self.refresh_tool_options()
        if self.local_access.get():
            self.status.set("检索会发送资料目录中的文件名和元数据。发送具体内容另行确认。")

    def choose_material_directory(self):
        if self.send_button.instate(["disabled"]):
            return
        chosen = filedialog.askdirectory(
            title="选择资料目录（文件名和元数据可发给 DeepSeek）",
            mustexist=True, parent=self.root,
        )
        if chosen:
            try:
                directory = Path(chosen).resolve(strict=True)
                if metadata_only(directory.parent, directory) or directory.is_relative_to(config.BACKUP_DIRECTORY.resolve()):
                    raise _errors.make_error(ValueError, "chat_view_choose_directory_l554", _sz.UI_CHAT_VIEW_INVALID_DIR)
            except (ValueError, OSError):
                self.status.set("无法使用所选资料目录。")
                return
            self.material_directory = directory
            self.directory_label.configure(text=str(directory))

    def clear_attachments(self):
        if not self.send_button.instate(["disabled"]):
            self.attachments = ()
            self.refresh_draft()

    def refresh_draft(self):
        lines = []
        if self.attachments:
            names = "、".join(path.name for path in self.attachments)
            lines.append("发送时上传到 DeepSeek：" + names[:175] + ("…" if len(names) > 175 else ""))
        if self.attachments:
            self.attachment_notice.grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))
        else:
            self.attachment_notice.grid_remove()
        if lines:
            self.draft_context.set("\n".join(lines))
            self.draft_frame.grid()
        else:
            self.draft_frame.grid_remove()

    def choose_attachments(self):
        if self.send_button.instate(["disabled"]):
            return
        selection = filedialog.askopenfilenames(
            parent=self.root, title="选择附件（点发送后上传到 DeepSeek）",
            filetypes=[
                ("图片、文档、表格与文本", " ".join(
                    "*" + ext for ext in sorted(IMAGE_EXTENSIONS | DOCUMENT_EXTENSIONS | DATA_EXTENSIONS)
                )),
                ("所有文件", "*"),
            ],
        )
        if not selection:
            return
        paths = tuple(dict.fromkeys((*self.attachments, *(Path(path) for path in selection))))
        try:
            for path in paths:
                _, limit = attachment_spec(path)
                if not 0 < path.stat().st_size <= limit * 1024**2:
                    raise _errors.make_error(AttachmentError, "chat_view_choose_attachments_l600", _sz.UI_CHAT_VIEW_ATTACHMENT_SIZE, name=path.name, limit=limit)
        except (AttachmentError, OSError) as error:
            self.status.set(str(error))
            return
        self.attachments = paths
        self.refresh_draft()
