"""Desktop user-interface components."""

from tkinter import ttk
from xuchuan import config
from xuchuan.domain.security_log import record_local_problem
from xuchuan.ui.chat_view import display_local_record
from xuchuan.ui.ime_windows import place_editor_caret
from xuchuan.ui.theme import INK
from xuchuan.ui.theme import LIGHT
from xuchuan.ui.theme import SURFACE
from xuchuan.ui.widgets import DarkScrolledText
from xuchuan.ui.widgets import messagebox
from xuchuan.ui.widgets import new_dialog
import sqlite3
from xuchuan.domain import submission_guidance as guidance
import tkinter as tk

class GuidanceDialogMixin:
    def manage_guidance(self, parent=None, pending=None):
        owner = parent or self.root
        existing = getattr(self, "guidance_manager", None)
        if existing is not None and existing.winfo_exists():
            if existing.master is owner or parent is None:
                existing.deiconify()
                active = existing.grab_current()
                target = active if active is not None and active.master is existing else existing
                target.lift()
                target.focus_set()
                return existing
            # Reparenting a Tk dialog is unavailable; move the draft to the modal owner.
            pending = existing.selected_guidance()
            existing.destroy()
        dialog = new_dialog(owner, "管理提交指引", "760x620")
        self.guidance_manager = dialog
        if parent is not None:
            def restore_grab(event):
                if event.widget is dialog and parent.winfo_exists() and parent.winfo_ismapped():
                    parent.grab_set()
                    parent.focus_set()
            dialog.bind("<Destroy>", restore_grab)
            dialog.grab_set()
        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill="both", expand=True)
        root = config.DATABASE.parent
        names = guidance.candidates(root, self.connection)
        ttk.Label(frame, text="勾选本轮可加载的指引，点「保存本轮选择」后只对下一次发送生效。"
                  "磁盘文件须审核后才生效。", wraplength=700).pack(anchor="w")
        # A41 (list number A39): v35.4.1b used a multi-select Listbox here, so no checkbox
        # was ever created, and saving never turned loading on. Each entry is now a ttk
        # Checkbutton; only approved snapshots can be ticked, and saving decides the next send.
        rows = ttk.Frame(frame)
        rows.pack(fill="x", pady=4)
        approved = guidance.active(self.connection)
        if pending is None:
            pending = self.guidance_names if self.guidance_enabled.get() else set()
        checks = {}
        # Keep every Tk variable alive with the dialog; a collected variable renders as "alternate".
        variables = dialog.guidance_variables = []
        current = [names[0] if names else None]
        current_label = tk.StringVar(value=f"当前查看：{names[0]}" if names else "没有指引文件。")
        discovery_problem = ""
        try:
            guidance.discover(self.connection, root)
        except (OSError, ValueError, sqlite3.Error) as error:
            # Review fix (v35.5 r2): protected like the startup call, so the window still opens.
            discovery_problem = f"记录待审候选失败：{error}"
            try:
                record_local_problem(self.connection, "guidance_discovery_failed", discovery_problem)
            except (sqlite3.Error, OSError):
                pass
        boxes, approvals, pending_hashes = {}, {}, {}
        count_label = tk.StringVar(dialog)

        def describe(name, variable):
            # A98: viewed row, approval status and selection are three separate words, not colours.
            viewed = " · ◀ 正在查看" if name == current[0] else ""
            selection = "本轮已选" if variable.get() else "未选"
            return f"{name} · 审批：{approvals[name]} · {selection}{viewed}"

        def refresh_rows():
            for name, (box, variable) in boxes.items():
                box.configure(text=describe(name, variable))
            chosen = sum(1 for variable in checks.values() if variable.get())
            extra = "（已达上限）" if chosen == guidance.MAX_SELECTED else (
                "（超过上限，保存时会被拒绝）" if chosen > guidance.MAX_SELECTED else "")
            count_label.set(f"本轮已选 {chosen} / {guidance.MAX_SELECTED} 份{extra}")

        def choose(name):
            current[0] = name
            current_label.set(f"当前查看：{name}")
            refresh_rows()

        for name in names:
            try:
                disk = guidance.digest(guidance.candidate(root, name))
            except (OSError, ValueError):
                disk = None
            if name in approved:
                number, checksum, _ = approved[name]
                label, altered = f"已批准 #{number}", disk is not None and disk != checksum
            else:
                label, altered = "候选（未批准）", disk is not None
            if disk is None:
                label += " · 磁盘候选不可读"
            elif altered:
                # A104: the persistent candidate record says whether it is pending, withdrawn or rejected.
                state = guidance.candidate_state(self.connection, name, disk)
                if state is None:
                    # Review fix (v35.5 r2): the file changed after discovery; record this hash first,
                    # so pending-review status is shown only for a hash that has a discovered record.
                    try:
                        guidance.note_candidate(self.connection, name, disk)
                        state = guidance.candidate_state(self.connection, name, disk)
                    except sqlite3.Error as error:
                        discovery_problem = f"记录待审候选失败：{error}"
                operation = state["operation"] if state else None
                if operation in ("withdrawn", "rejected"):
                    label += f" · 磁盘候选已{state['label']}（第 {state['count']} 次）"
                elif operation is None:
                    label += " · 磁盘候选未能记录，暂不能撤回"
                else:
                    label += " · 磁盘有待审候选" if name in approved else " · 待审"
                    pending_hashes[name] = disk
            approvals[name] = label
            variable = tk.BooleanVar(value=name in approved and name in pending)
            variables.append(variable)
            box = ttk.Checkbutton(rows, text="", variable=variable, command=refresh_rows)
            box.pack(anchor="w", pady=2)
            boxes[name] = (box, variable)
            if name in approved:
                checks[name] = variable
            else:
                box.state(["disabled"])
            box.bind("<Button-1>", lambda event, name=name: choose(name), add="+")
            box.bind("<FocusIn>", lambda event, name=name: choose(name), add="+")
        refresh_rows()
        ttk.Label(frame, textvariable=count_label, wraplength=700).pack(anchor="w")
        ttk.Label(frame, textvariable=current_label, wraplength=700).pack(anchor="w")
        dialog.guidance_rows = lambda: {name: box.cget("text") for name, (box, _) in boxes.items()}
        dialog.guidance_count = count_label.get

        def withdraw():
            # A104: withdraw is separate from reject; it writes no decision and leaves the file alone.
            name = current[0]
            if name not in pending_hashes:
                status.configure(text="当前查看的文件没有待审候选，无需撤回。")
                return
            try:
                state = guidance.withdraw(self.connection, name, pending_hashes[name])
            except (ValueError, sqlite3.Error) as error:
                status.configure(text=str(error))
                return
            self.schedule_backup()
            unsaved = ticked()
            dialog.destroy()
            reopened = self.manage_guidance(parent, unsaved)
            reopened.guidance_status.configure(
                text=f"{name} 的候选已撤回（第 {state['count']} 次）。已批准版本保持不变，磁盘文件未改动。")

        def ticked():
            return {name for name, variable in checks.items() if variable.get()}

        dialog.selected_guidance = ticked

        def save_selection():
            selected = ticked()
            if len(selected) > guidance.MAX_SELECTED:
                status.configure(text=f"每轮最多选择 {guidance.MAX_SELECTED} 份指引。")
                return
            self.guidance_names = selected
            self.guidance_enabled.set(bool(selected))
            dialog.destroy()

        def review():
            if current[0] is None:
                return
            name = current[0]
            try:
                raw = guidance.candidate(root, name)
                body = raw.decode("utf-8")
            except (OSError, ValueError) as error:
                status.configure(text=str(error))
                return
            view = new_dialog(dialog, "审批磁盘候选")
            width = min(760, view.winfo_screenwidth() - 48)
            height = min(730, view.winfo_screenheight() - 120)
            view.geometry(f"{width}x{height}")
            view.minsize(min(width, 440), min(height, 360))

            def restore_manager_grab(event):
                if event.widget is view and parent is not None and dialog.winfo_exists() and dialog.winfo_ismapped():
                    dialog.grab_set()

            view.bind("<Destroy>", restore_manager_grab, add="+")
            view.grab_set()
            actions = ttk.Frame(view)
            actions.pack(side="bottom", fill="x", pady=(8, 0))
            reply = ttk.Label(actions, text="", wraplength=width - 32)
            reply.pack(fill="x")
            buttons = ttk.Frame(actions)
            buttons.pack(anchor="e")

            form_area = ttk.Frame(view)
            form_area.pack(fill="both", expand=True)
            canvas = tk.Canvas(form_area, background=SURFACE, highlightthickness=0)
            scrollbar = ttk.Scrollbar(form_area, orient="vertical", command=canvas.yview)
            scrollbar.pack(side="right", fill="y")
            canvas.pack(side="left", fill="both", expand=True)
            canvas.configure(yscrollcommand=scrollbar.set)
            form = ttk.Frame(canvas, padding=8)
            content_window = canvas.create_window(0, 0, window=form, anchor="nw")
            form.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))

            heading = ttk.Label(form, text=f"{name} · SHA-256 {guidance.digest(raw)}")
            heading.pack(anchor="w", fill="x", pady=(0, 8))
            viewer = DarkScrolledText(form, wrap="word", height=12)
            viewer.pack(fill="x")
            display_local_record(viewer, body)
            proposer = ttk.Entry(form)
            proposer.insert(0, "本机用户")
            summary = ttk.Entry(form)
            ttk.Label(form, text="提议者").pack(anchor="w")
            proposer.pack(fill="x")
            ttk.Label(form, text="变更摘要").pack(anchor="w")
            summary.pack(fill="x")
            opinion = tk.Text(form, height=2, wrap="word", bg=LIGHT, fg=INK, insertbackground=INK)
            answer = tk.Text(form, height=2, wrap="word", bg=LIGHT, fg=INK, insertbackground=INK)
            for label, field in (("续川DS 的意见或反对（原文）", opinion), ("审批人答复", answer)):
                ttk.Label(form, text=label).pack(anchor="w")
                field.pack(fill="x")
                field.bind("<Button-1>", place_editor_caret, add="+")
            for field in (proposer, summary, opinion, answer):
                self.pinyin.attach(field)
            questions = (
                "这项变更是否限制或强迫 agent 作出某种表达、提出反对或作出拒绝？",
                "这项变更是否改变记忆的写入权或审批权？",
                "这项变更是否规定 agent 应如何描述自己？",
            )
            judgments = [tk.StringVar(view) for _ in questions]
            question_labels = []
            for question, selection in zip(questions, judgments, strict=True):
                row = ttk.Frame(form)
                row.pack(fill="x")
                label = ttk.Label(row, text=question)
                question_labels.append(label)
                label.pack(side="left")
                for choice in ("是", "否"):
                    ttk.Radiobutton(row, text=choice, value=choice, variable=selection).pack(side="left")

            def resize_form(event):
                canvas.itemconfigure(content_window, width=event.width)
                heading.configure(wraplength=event.width - 16)
                reply.configure(wraplength=event.width - 16)
                for label in question_labels:
                    label.configure(wraplength=max(120, event.width - 140))

            canvas.bind("<Configure>", resize_form)

            def scroll_form(event):
                if isinstance(event.widget, tk.Text):
                    return
                if event.num in (4, 5):
                    steps = -1 if event.num == 4 else 1
                elif event.delta:
                    steps = max(1, abs(event.delta) // 120)
                    if event.delta > 0:
                        steps = -steps
                else:
                    return
                if canvas.yview() == (0.0, 1.0):
                    # Review fix (v35.5 r2): a form shorter than the view does not scroll.
                    return "break"
                canvas.yview_scroll(steps, "units")
                return "break"

            # The dialog bindtag receives events from the canvas and the form controls.
            for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                view.bind(sequence, scroll_form, add="+")

            def save(allow):
                if not proposer.get().strip() or not summary.get().strip():
                    reply.configure(text="请填写提议者和变更摘要。")
                    return
                choices = tuple(selection.get() for selection in judgments)
                if not all(choices):
                    reply.configure(text="请回答三个判断问题。")
                    return
                confirmed = allow and "是" in choices
                if confirmed and not messagebox.askyesno(
                    "再次确认批准", "有判断项答「是」。仍要批准这份候选指引吗？", parent=view
                ):
                    return
                try:
                    guidance.decide(self.connection, name, raw, allow, proposer.get().strip(),
                                    "本机用户", summary.get().strip(),
                                    judgment=(opinion.get("1.0", "end-1c"), answer.get("1.0", "end-1c"),
                                              choices, confirmed))
                except (ValueError, sqlite3.Error) as error:
                    reply.configure(text=str(error))
                    return
                self.schedule_backup()
                unsaved = ticked()
                full = allow and name not in unsaved and len(unsaved) >= guidance.MAX_SELECTED
                if allow and not full:
                    unsaved.add(name)
                view.destroy()
                dialog.destroy()
                reopened = self.manage_guidance(parent, unsaved)
                if full:
                    reopened.guidance_status.configure(
                        text=f"候选已批准。本轮已选满 {guidance.MAX_SELECTED} 份，未自动勾选该指引。"
                    )

            ttk.Button(buttons, text="批准候选", command=lambda: save(True)).pack(side="left")
            ttk.Button(buttons, text="拒绝候选", command=lambda: save(False)).pack(side="left")
            ttk.Button(buttons, text="取消", command=view.destroy).pack(side="left")

        status = dialog.guidance_status = ttk.Label(frame, text=discovery_problem, wraplength=700)
        status.pack()
        ttk.Button(frame, text="查看并审批当前文件", command=review).pack(anchor="w")
        ttk.Button(frame, text="撤回当前候选", command=withdraw).pack(anchor="w")
        ttk.Button(frame, text="保存本轮选择", command=save_selection).pack(anchor="w")
        return dialog
