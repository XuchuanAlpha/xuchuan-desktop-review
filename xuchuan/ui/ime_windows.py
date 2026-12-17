"""Desktop editor input and caret handling."""
import os
import tkinter as tk


def main_digit_scan(flags):
    scan = (flags >> 16) & 0xFF
    return scan if not flags & (1 << 24) and 0x02 <= scan <= 0x0B else 0

def pinyin_physical_key(message, virtual_key, flags):
    scan = (flags >> 16) & 0xFF
    if flags & (1 << 24):
        return 0
    if message in (0x0102, 0x0286) and virtual_key not in (0, 0x7F, ord("。"), ord("－")):
        return 0
    if scan == 0x34:
        return 0xBE
    if scan == 0x0C:
        return 0xBD
    return virtual_key if message == 0x0100 and virtual_key in (0xBE, 0xBD) else 0


def wanted_pinyin_punctuation(virtual_key, previous_character):
    if virtual_key in (0xBD, 0x6D):  # Main keyboard minus or keypad subtract.
        return "-"
    if virtual_key in (0xBE, 0x6E) and previous_character.isdecimal():
        return "."
    return ""


TEXT_COMMIT_MESSAGES = (0x0102, 0x0286)  # WM_CHAR, WM_IME_CHAR
EDITOR_CHARACTERS = frozenset("#%&-.")


def misrouted_editor_command(message, value, flags):
    if message != 0x0100 or flags & (1 << 24):
        return False
    scan = (flags >> 16) & 0xFF
    physical_text_key = bool(main_digit_scan(flags) or scan in (0x0C, 0x34))
    return physical_text_key and value in (0x08, *range(0x21, 0x29), 0x2D, 0x2E)


def committed_editor_character(message, value):
    if message in TEXT_COMMIT_MESSAGES and 0 <= value <= 0xFFFF:
        char = chr(value)
        if char in EDITOR_CHARACTERS:
            return char
    return ""


def suppress_plain_insert(state):
    return not state & (0x01 | 0x04 | 0x08 | 0x20000)


def widget_is_editable(widget):
    """Return True iff widget's Tk state is 'normal' (handles Tcl_Obj on ttk.Entry)."""
    return str(widget.cget("state")) == "normal"


def insert_editor_character(widget, character):
    """Use the widget's text edit path, retaining selection/undo behavior."""
    if not character or not widget_is_editable(widget):
        return False
    kind = widget.winfo_class()
    if kind == "Text":
        procedure = "tk::TextInsert"
    elif kind == "TEntry":
        procedure = "ttk::entry::Insert"
    else:
        return False
    widget.tk.call(procedure, widget._w, character)
    return True


class WindowsPinyinPunctuation:
    """Route committed characters in this app's Windows editors before Tk key bindings."""
    def __init__(self):
        self.widgets = {}
        self.subclassed = set()
        self.handle = None
        self.install_attempted = False

    def attach(self, widget):
        if os.name != "nt":
            return
        hwnd = widget.winfo_id()
        self.widgets[hwnd] = widget
        widget.bind("<Destroy>", lambda event: self.detach(hwnd), add="+")

        def fallback(event):
            char = getattr(event, "char", "")
            if (char in EDITOR_CHARACTERS and not event.state & (0x04 | 0x08 | 0x20000)
                and insert_editor_character(widget, char)):
                return "break"
            return None

        widget.bind("<KeyPress>", fallback, add="+")

        def plain_insert(event):
            # Older Tk can report the text "-" with Insert as the keysym.
            if getattr(event, "char", "") in EDITOR_CHARACTERS:
                return fallback(event)
            if suppress_plain_insert(event.state):
                return "break"
            return None

        widget.bind("<KeyPress-Insert>", plain_insert, add="+")
        if not self.install_attempted:
            self.install_attempted = True
            try:
                self.install()
            except (OSError, AttributeError):
                pass
        if hasattr(self, "set_subclass") and self.set_subclass(hwnd, self.subclass_callback, 1, 0):
            self.subclassed.add(hwnd)

    def detach(self, hwnd):
        self.widgets.pop(hwnd, None)
        if hwnd in self.subclassed:
            self.remove_subclass(hwnd, self.subclass_callback, 1)
            self.subclassed.remove(hwnd)
        if not self.widgets:
            if self.handle is None or self.unhook(self.handle):
                self.handle = None
                self.install_attempted = False

    def install(self):
        import ctypes as ct
        from ctypes import wintypes as wt

        user = ct.WinDLL("user32")
        imm = ct.WinDLL("imm32")
        kernel = ct.WinDLL("kernel32")
        controls = ct.WinDLL("comctl32")
        proc_type = ct.WINFUNCTYPE(ct.c_ssize_t, ct.c_int, wt.WPARAM, wt.LPARAM)
        subclass_type = ct.WINFUNCTYPE(ct.c_ssize_t, wt.HWND, wt.UINT,
                                     wt.WPARAM, wt.LPARAM, ct.c_size_t, ct.c_size_t)

        def api(dll, name, result, *params):
            procedure = getattr(dll, name)
            procedure.restype = result
            procedure.argtypes = params
            return procedure

        set_hook = api(user, "SetWindowsHookExW", wt.HANDLE, ct.c_int, proc_type, wt.HANDLE, wt.DWORD)
        call_next = api(user, "CallNextHookEx", ct.c_ssize_t, wt.HANDLE, ct.c_int, wt.WPARAM, wt.LPARAM)
        self.unhook = api(user, "UnhookWindowsHookEx", wt.BOOL, wt.HANDLE)
        set_subclass = api(controls, "SetWindowSubclass", wt.BOOL, wt.HWND, subclass_type,
                           ct.c_size_t, ct.c_size_t)
        self.remove_subclass = api(controls, "RemoveWindowSubclass", wt.BOOL,
                                   wt.HWND, subclass_type, ct.c_size_t)
        call_subclass = api(controls, "DefSubclassProc", ct.c_ssize_t, wt.HWND, wt.UINT,
                            wt.WPARAM, wt.LPARAM)
        get_focus = api(user, "GetFocus", wt.HWND)
        get_key_state = api(user, "GetKeyState", ct.c_short, ct.c_int)
        key_state = api(user, "GetKeyboardState", wt.BOOL, ct.POINTER(wt.BYTE))
        scan_to_key = api(user, "MapVirtualKeyExW", wt.UINT, wt.UINT, wt.UINT, wt.HANDLE)
        to_unicode = api(user, "ToUnicodeEx", ct.c_int, wt.UINT, wt.UINT, ct.POINTER(wt.BYTE),
                         wt.LPWSTR, ct.c_int, wt.UINT, wt.HANDLE)
        keyboard_layout = api(user, "GetKeyboardLayout", wt.HANDLE, wt.DWORD)
        thread_id = api(kernel, "GetCurrentThreadId", wt.DWORD)
        original_key = api(imm, "ImmGetVirtualKey", wt.UINT, wt.HWND)
        get_context = api(imm, "ImmGetContext", wt.HANDLE, wt.HWND)
        release_context = api(imm, "ImmReleaseContext", wt.BOOL, wt.HWND, wt.HANDLE)
        composition = api(imm, "ImmGetCompositionStringW", wt.LONG,
                          wt.HANDLE, wt.DWORD, ct.c_void_p, wt.DWORD)

        def composing(hwnd):
            context = get_context(hwnd)
            if not context:
                return False
            try:
                return composition(context, 0x0008, None, 0) > 0  # GCS_COMPSTR
            finally:
                release_context(hwnd, context)

        def controlled():
            return any(get_key_state(modifier) < 0 for modifier in (0x11, 0x12))

        def committed(hwnd, kind, value):
            widget = self.widgets.get(hwnd)
            char = committed_editor_character(kind, value)
            return bool(widget is not None and char and not controlled()
                        and insert_editor_character(widget, char))

        @subclass_type
        def subclass(hwnd, kind, value, flags, identifier, reference):
            try:
                if committed(hwnd, kind, value):
                    return 0
            except (OSError, tk.TclError):
                pass
            return call_subclass(hwnd, kind, value, flags)

        def consume(message):
            # Never turn a text character into a synthesized WM_CHAR. Insert
            # it via Tk's text path and discard this event to avoid a second edit.
            message.message = 0  # WM_NULL
            message.wParam = 0
            message.lParam = 0

        def normalize(message):
            hwnd = message.hWnd
            widget = self.widgets.get(hwnd)
            if widget is None or hwnd != get_focus():
                return
            if committed(hwnd, message.message, message.wParam):
                consume(message)
                return
            if message.message != 0x0100 or controlled() or not widget_is_editable(widget):
                return
            if composing(hwnd):
                # Leave the composition to the IME. Its actual text commit is
                # handled above or by the editor subclass. A navigation VK
                # with a known physical printable key must not edit the text.
                if misrouted_editor_command(message.message, message.wParam, message.lParam):
                    consume(message)
                return

            scan = main_digit_scan(message.lParam)
            shift = get_key_state(0x10) < 0
            character = ""
            layout = keyboard_layout(0)
            if scan and shift:
                keys = (wt.BYTE * 256)()
                output = ct.create_unicode_buffer(8)
                vk = scan_to_key(scan, 3, layout)
                if vk and key_state(keys) and to_unicode(vk, scan, keys, output, len(output), 4, layout) == 1:
                    value = output.value
                    if len(value) == 1 and value.isprintable() and not value.isspace():
                        character = value
            elif not shift and (layout or 0) & 0x3FF == 0x04:
                key = message.wParam
                if key == 0xE5:  # VK_PROCESSKEY
                    key = original_key(hwnd)
                key = pinyin_physical_key(message.message, key, message.lParam)
                if key:
                    if widget.winfo_class() == "Text":
                        selection = widget.tag_ranges("sel")
                        position = selection[0] if selection else "insert"
                        before = widget.get(f"{position} -1c", position)
                    else:
                        position = widget.index("sel.first") if widget.selection_present() else widget.index("insert")
                        before = widget.get()[position - 1:position] if position else ""
                    character = wanted_pinyin_punctuation(key, before)
            if character and insert_editor_character(widget, character):
                consume(message)

        @proc_type
        def callback(code, action, address):
            if code == 0 and action == 1 and address:  # HC_ACTION / PM_REMOVE
                try:
                    normalize(ct.cast(address, ct.POINTER(wt.MSG)).contents)
                except (OSError, tk.TclError):
                    pass
            return call_next(self.handle, code, action, address)

        self.subclass_callback = subclass
        self.set_subclass = set_subclass
        self.callback = callback
        self.handle = set_hook(3, callback, None, thread_id())  # WH_GETMESSAGE


def place_editor_caret(event):
    widget = event.widget
    if not widget_is_editable(widget):
        return None
    line = widget.index(f"@0,{event.y} display linestart")
    bounds = widget.dlineinfo(line)
    if bounds is None:
        return None
    x, y, width, height, _ = bounds
    if not y <= event.y < y + height or event.x < x + width:
        return None
    target = widget.index(f"{line} display lineend")
    try:
        # Reuse Tk's selection/drag initialization, then correct its click target.
        widget.tk.call("tk::TextButton1", widget._w, event.x, event.y)
        anchor = widget.tk.call("tk::TextAnchor", widget._w)
    except tk.TclError:
        return None
    widget.tag_remove("sel", "1.0", "end")
    widget.mark_set("insert", target)
    widget.mark_set(anchor, target)
    return "break"
