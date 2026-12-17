"""Desktop user-interface components."""

from tkinter import scrolledtext
from tkinter import ttk
from xuchuan.ui.theme import ACCENT
from xuchuan.ui.theme import INK
from xuchuan.ui.theme import LIGHT
from xuchuan.ui.theme import MUTED
from xuchuan.ui.theme import PEER_BUBBLE
from xuchuan.ui.theme import SURFACE
import tkinter as tk

class DarkScrolledText(scrolledtext.ScrolledText):
    def __init__(self, parent, **options):
        options.setdefault("background", LIGHT)
        options.setdefault("foreground", INK)
        options.setdefault("insertbackground", INK)
        options.setdefault("selectbackground", ACCENT)
        options.setdefault("highlightbackground", LIGHT)
        options.setdefault("highlightcolor", ACCENT)
        super().__init__(parent, **options)
        self.vbar.destroy()
        self.vbar = ttk.Scrollbar(self.frame, command=self.yview)
        self.vbar.pack(side="right", fill="y", before=self._w)
        self.configure(yscrollcommand=self.vbar.set)

def shared_table_style(parent, font):
    style = ttk.Style(parent)
    style.configure("Notes.Treeview", background="#172a3a", fieldbackground="#172a3a",
                    foreground="#f2f7fc", rowheight=30)
    style.configure("Notes.Treeview.Heading", background="#34536e",
                    foreground="#ffffff", font=font)
    style.map("Notes.Treeview", background=[("selected", "#2e668d")],
              foreground=[("selected", "#ffffff")])

def new_dialog(parent, title="", geometry=None):
    """Single application-owned dialog factory, including startup error paths."""
    style = ttk.Style(parent)
    if style.theme_use() != "clam":
        style.theme_use("clam")
    style.configure(".", background=SURFACE, foreground=INK, fieldbackground=LIGHT,
                    bordercolor=PEER_BUBBLE, lightcolor=PEER_BUBBLE, darkcolor=PEER_BUBBLE)
    style.map("TButton", background=[("active", PEER_BUBBLE)])
    dialog = tk.Toplevel(parent)
    dialog.configure(background=SURFACE, padx=10, pady=10)
    if parent is not None and parent.winfo_toplevel().wm_state() != "withdrawn":
        dialog.transient(parent)
    dialog.title(title)
    if geometry:
        dialog.geometry(geometry)
    return dialog

class ThemedMessages:
    """Drop-in subset of message dialogs; closing never approves an action."""
    @staticmethod
    def show(title, message, parent=None, confirm=False):
        parent = parent or tk._default_root
        previous_grab = parent.grab_current()
        dialog = new_dialog(parent, title)
        result = [False]
        ttk.Label(dialog, text=str(message), wraplength=560, padding=12).pack(fill="x")
        buttons = ttk.Frame(dialog, padding=10)
        buttons.pack(fill="x")
        def finish(value=False):
            result[0] = value
            dialog.destroy()
        if confirm:
            ttk.Button(buttons, text="取消", command=finish).pack(side="right", padx=5)
        ttk.Button(buttons, text="确认" if confirm else "关闭",
                   command=lambda: finish(True)).pack(side="right", padx=5)
        dialog.bind("<Escape>", lambda event: finish())
        dialog.protocol("WM_DELETE_WINDOW", finish)
        dialog.grab_set()
        parent.wait_window(dialog)
        if previous_grab is not None and previous_grab.winfo_exists():
            previous_grab.grab_set()
        return result[0]

    @classmethod
    def askyesno(cls, title, message, parent=None):
        return cls.show(title, message, parent, confirm=True)

    @classmethod
    def showinfo(cls, title, message, parent=None):
        return cls.show(title, message, parent)

    showwarning = showinfo
    showerror = showinfo

messagebox = ThemedMessages()

def dark_interactions(style):
    controls = ("TButton", "Send.TButton", "TMenubutton", "TCombobox",
                "TCheckbutton", "TRadiobutton", "TEntry", "Vertical.TScrollbar",
                "Horizontal.TScrollbar", "Notes.Treeview.Heading", "Treeview.Heading")
    for name in controls:
        base = ACCENT if name == "Send.TButton" else LIGHT
        style.map(
            name,
            background=[("disabled", LIGHT), ("pressed", "#315e77"), ("active", "#294965"),
                        ("focus", "#263d53"), ("!disabled", base)],
            foreground=[("disabled", MUTED), ("!disabled", INK)],
            bordercolor=[("focus", "#6aaed9"), ("!focus", "#365269")],
            arrowcolor=[("disabled", MUTED), ("!disabled", INK)],
            lightcolor=[("active", "#3b607a"), ("!active", "#365269")],
            darkcolor=[("active", "#22384b"), ("!active", "#22384b")],
        )
    for name in ("TCombobox", "TEntry"):
        style.map(name,
                  fieldbackground=[("disabled", LIGHT), ("focus", "#284157"),
                                   ("active", "#24384f"), ("!disabled", LIGHT)],
                  selectbackground=[("!disabled", ACCENT)],
                  selectforeground=[("!disabled", INK)])
    style.configure("Vertical.TScrollbar", troughcolor=SURFACE)
    style.configure("Horizontal.TScrollbar", troughcolor=SURFACE)
