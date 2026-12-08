"""The window's three small dialogs: book above the cap?, edit a field, and start a new day. Themed, never stock.

Each dialog sits over the main window, closes with Esc, and ignores a key still held from the press that
opened it (a held Return must never also answer the dialog).
"""
from __future__ import annotations

import logging
import tkinter as tk
from tkinter import ttk

from freight_desk.gui import format as fmt
from freight_desk.gui import parts, theme, widgets, wording
from freight_desk.gui.parts import SPACE
from freight_desk.gui.scale import px

log = logging.getLogger(__name__)


class Dialog(tk.Toplevel):
    """A themed modal panel over the main window: a title, a body, and a row of buttons at the bottom right."""

    WIDTH = px(480)
    PAD = px(24)
    TEXT_WIDTH = WIDTH - 2 * PAD  # dialog text wraps here, so the panel keeps its width as messages change

    def __init__(self, root: tk.Misc, title: str, on_close=None) -> None:
        """Build the empty panel; subclasses fill self.body and add buttons with self.button()."""
        super().__init__(root)
        c = parts.colors()
        self.withdraw()  # placed before it is shown, so it never flashes at a default spot
        self.title("Freight Desk")  # the question itself is the panel's heading; the title bar needn't repeat it
        self.configure(background=c["surface"])  # the window's own frame is the edge: no card inside a window
        self.resizable(False, False)
        self.transient(root.winfo_toplevel())
        self.on_close = on_close
        self.gate = parts.KeyGate()
        self.gate.hold()  # the key that opened the dialog may still be down
        self.body = parts.frame(self, ground=c["surface"])
        self.body.pack(fill="both", expand=True, padx=self.PAD, pady=self.PAD)
        self.text(self.body, title, kind="section").pack(fill="x")
        self.content = parts.frame(self.body)
        self.content.pack(fill="both", expand=True, pady=(px(12), 0))
        self.buttons = parts.frame(self.body)
        self.buttons.pack(fill="x", pady=(px(24), 0))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _e: self.close())

    def text(self, parent: tk.Misc, words: str, **options) -> tk.Label:
        """Return a themed label that wraps at the dialog's text width."""
        widget = parts.label(parent, "", wraplength=self.TEXT_WIDTH, **options)
        parts.set_text(widget, words)
        return widget

    def button(self, text: str, kind: str, command) -> widgets.Button:
        """Add a button to the bottom row; the first one added sits furthest right."""
        widget = widgets.Button(self.buttons, text, kind=kind, command=command)
        widget.pack(side="right", padx=(SPACE // 2, 0))
        return widget

    def present(self, focus: tk.Misc | None = None) -> None:
        """Center the panel over the main window, show it, take the keyboard and focus a widget."""
        root = self.master.winfo_toplevel()
        self.update_idletasks()
        width = max(self.WIDTH, self.winfo_reqwidth())
        height = self.winfo_reqheight()
        x = root.winfo_rootx() + (root.winfo_width() - width) // 2
        y = root.winfo_rooty() + max(px(40), (root.winfo_height() - height) // 3)
        self.minsize(self.WIDTH, 1)
        self.geometry(f"+{x}+{y}")  # position only: the panel grows when a message appears instead of squeezing
        self.deiconify()
        self.lift()
        try:
            self.grab_set()
        except tk.TclError:
            pass  # not viewable yet (e.g. in tests); the dialog still works
        (focus or self).focus_set()

    def keyed(self, action) -> None:
        """Run a keyboard-triggered action unless it is a held key from before (see parts.KeyGate)."""
        if self.gate.allow():
            action()

    def close(self) -> None:
        """Close the panel and give the keyboard back to the main window."""
        try:
            self.grab_release()
        except tk.TclError:
            pass
        callback, self.on_close = self.on_close, None
        self.destroy()
        if callback:
            callback()


class ConfirmOverCap(Dialog):
    """Asks once before booking above the price cap: Book anyway / Keep looking (Esc = Keep looking)."""

    def __init__(self, root: tk.Misc, question: str, detail: str, on_yes, on_close=None) -> None:
        """Build the question; on_yes runs only when the coordinator picks Book anyway."""
        super().__init__(root, question, on_close)
        self.on_yes = on_yes
        self.text(self.content, detail, tone="muted").pack(fill="x")
        self.yes = self.button("Book anyway", "primary", self._yes)
        self.no = self.button("Keep looking", "secondary", self.close)
        self.present(self.no)

    def _yes(self) -> None:
        """Close, then book."""
        on_yes = self.on_yes
        self.close()
        on_yes()


class EditField(Dialog):
    """Edit one field of an order: a field list with plain names, a value box, the problem shown inline."""

    def __init__(self, root: tk.Misc, po: str, order, start_field: str, on_save, on_close=None) -> None:
        """Build the dialog; on_save(field, text) raises ValueError with a plain message when the value is refused."""
        super().__init__(root, f"Edit a field · {po}", on_close)
        self.order, self.on_save = order, on_save
        self.names = [name for _field, name in fmt.EDIT_FIELDS]
        self.fields = {name: field for field, name in fmt.EDIT_FIELDS}
        start_name = dict(fmt.EDIT_FIELDS).get(start_field, self.names[0])

        parts.label(self.content, "Field", kind="caption", tone="muted").pack(fill="x")
        self.field_var = tk.StringVar(value=start_name)
        self.picker = ttk.Combobox(self.content, textvariable=self.field_var, values=self.names, state="readonly",
                                   font=theme.font("body"), height=len(self.names))
        self.picker.pack(fill="x", pady=(px(4), px(16)))
        self.picker.bind("<<ComboboxSelected>>", lambda _e: self._load_value())

        parts.label(self.content, "New value", kind="caption", tone="muted").pack(fill="x")
        self.value_var = tk.StringVar()
        self.entry = ttk.Entry(self.content, textvariable=self.value_var, font=theme.font("body"))
        self.entry.pack(fill="x", pady=(px(4), 0))
        self.was = parts.label(self.content, "", kind="caption", tone="muted")
        self.was.pack(fill="x", pady=(px(4), 0))
        self.message = self.text(self.content, "", tone="danger")
        self.message.pack(fill="x", pady=(px(8), 0))
        self.value_var.trace_add("write", lambda *_: self.message.configure(text=""))

        self.save_button = self.button("Save", "primary", self.save)
        self.button("Cancel", "secondary", self.close)
        for key in ("<Return>", "<KP_Enter>"):
            self.entry.bind(key, lambda _e: (self.keyed(self.save), "break")[1])
        self._load_value()
        self.present(self.entry)

    @property
    def field(self) -> str:
        """Return the field id currently picked."""
        return self.fields[self.field_var.get()]

    def _load_value(self) -> None:
        """Fill the value box with the picked field's current value and select it for typing over."""
        self.value_var.set(fmt.field_text(self.order, self.field))
        self.was.configure(text=f"Now: {wording.now_text(self.order, self.field)}")
        self.entry.select_range(0, "end")
        self.entry.icursor("end")
        self.message.configure(text="")

    def save(self) -> None:
        """Save the value; a refused value shows its plain message under the box and keeps the dialog open."""
        try:
            self.on_save(self.field, self.value_var.get())
        except ValueError as error:
            self._refused(str(error))
            return
        except Exception:  # noqa: BLE001 - anything unplanned: one plain line here, the details in the log
            log.exception("Saving %s on %s failed", self.field, self.order.order_id)
            self._refused(fmt.FALLBACK_PROBLEM)
            return
        self.close()

    def _refused(self, text: str) -> None:
        """Show why the value wasn't saved and get the box ready to type it again."""
        parts.set_text(self.message, text)
        self.entry.focus_set()
        self.entry.select_range(0, "end")


class NewDay(Dialog):
    """Pick a sample day to start fresh; today's database is archived first."""

    def __init__(self, root: tk.Misc, names: list[str], current: str, on_start, on_close=None) -> None:
        """Build the picker; on_start(name) runs when the coordinator confirms."""
        super().__init__(root, "Start a new day", on_close)
        self.on_start = on_start
        self.days = {fmt.day_name_text(name): name for name in names}
        self.text(self.content, "Today's orders, timeline and decisions are archived first, so nothing is lost.",
                  tone="muted").pack(fill="x")
        parts.label(self.content, "Sample day", kind="caption", tone="muted").pack(fill="x", pady=(px(16), 0))
        self.day_var = tk.StringVar(value=fmt.day_name_text(current))
        self.picker = ttk.Combobox(self.content, textvariable=self.day_var, values=list(self.days),
                                   state="readonly", font=theme.font("body"))
        self.picker.pack(fill="x", pady=(px(4), 0))
        self.button("Start new day", "primary", self._start)
        cancel = self.button("Cancel", "secondary", self.close)
        self.present(cancel)

    def _start(self) -> None:
        """Close, then start the picked day."""
        name, on_start = self.days[self.day_var.get()], self.on_start
        self.close()
        on_start(name)
