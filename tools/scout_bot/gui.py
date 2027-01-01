"""Simple window for the Granado Espada M Scout Bot (tkinter).

Start it with ``python tools/scout_bot/gui.py`` or with the built
``tools/scout_bot/dist/ScoutBot.exe`` (that exe asks for administrator rights).

The window has:
* Scan (no clicks): read the current screen and write the result to the log.
* Start: run the automation. With "Reset heroes with blue tickets" on, the bot
  uses the Persuade tries and resets the hero with a blue Hero Persuasion Reset
  Ticket until the blue tickets are gone or a hero is recruited.
* Stop: ask the bot to stop. The bot stops before its next click.
* Open output folder: the log and screenshots are in %TEMP%/gem_scout_bot/<time>.

This tool is separate from GEM Index: it reads only the game screen and writes
only its own output folder.
"""
from __future__ import annotations

import os
import queue
import sys
import tempfile
import threading
import time
from pathlib import Path


def _add_tools_to_path():
    here = Path(__file__).resolve().parent
    if here.name == "scout_bot" and str(here.parent) not in sys.path:
        sys.path.insert(0, str(here.parent))


_add_tools_to_path()

import tkinter as tk  # noqa: E402
from tkinter import messagebox, scrolledtext, ttk  # noqa: E402

from scout_bot import vision  # noqa: E402
from scout_bot.bot import (  # noqa: E402
    BotError,
    GameWindow,
    ScoutBot,
    StopRequested,
    is_admin,
    make_dpi_aware,
    parse_slots,
)

APP_TITLE = "Granado Espada M - Scout Bot"
POLL_MS = 120


class ScoutBotApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.messages: queue.Queue = queue.Queue()
        self.worker: threading.Thread | None = None
        self.out_dir: Path | None = None
        self.stop_event = threading.Event()

        root.title(APP_TITLE)
        root.geometry("840x620")
        root.minsize(680, 480)

        main = ttk.Frame(root, padding=12)
        main.pack(fill=tk.BOTH, expand=True)

        self.status_var = tk.StringVar(
            value="Ready. Open the Scout screen in the game, then press Start."
        )
        ttk.Label(main, textvariable=self.status_var, wraplength=780, justify=tk.LEFT).pack(anchor=tk.W)

        admin_text = (
            "Administrator: yes"
            if is_admin()
            else "Administrator: no - live runs need 'Run as administrator' (the exe asks for it)"
        )
        ttk.Label(main, text=admin_text, foreground="#555555").pack(anchor=tk.W, pady=(4, 10))

        options = ttk.LabelFrame(main, text="Options", padding=10)
        options.pack(fill=tk.X)
        self.reset_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            options,
            text="Reset heroes with blue tickets until the blue tickets are gone",
            variable=self.reset_var,
        ).grid(row=0, column=0, columnspan=4, sticky=tk.W)
        ttk.Label(options, text="Max resets per run:").grid(row=1, column=0, sticky=tk.W, pady=(8, 0))
        self.max_resets_var = tk.StringVar(value="99")
        ttk.Entry(options, textvariable=self.max_resets_var, width=6).grid(
            row=1, column=1, sticky=tk.W, padx=(6, 22), pady=(8, 0)
        )
        ttk.Label(options, text="Hero slots (blank = all 1-9, example: 9):").grid(
            row=1, column=2, sticky=tk.W, pady=(8, 0)
        )
        self.slots_var = tk.StringVar(value="")
        ttk.Entry(options, textvariable=self.slots_var, width=12).grid(
            row=1, column=3, sticky=tk.W, padx=(6, 0), pady=(8, 0)
        )

        buttons = ttk.Frame(main)
        buttons.pack(fill=tk.X, pady=10)
        self.scan_button = ttk.Button(buttons, text="Scan (no clicks)", command=lambda: self.start(dry_run=True))
        self.scan_button.pack(side=tk.LEFT)
        self.start_button = ttk.Button(buttons, text="Start", command=lambda: self.start(dry_run=False))
        self.start_button.pack(side=tk.LEFT, padx=(8, 0))
        self.stop_button = ttk.Button(buttons, text="Stop", command=self.request_stop, state=tk.DISABLED)
        self.stop_button.pack(side=tk.LEFT, padx=(8, 0))
        self.folder_button = ttk.Button(buttons, text="Open output folder", command=self.open_folder)
        self.folder_button.pack(side=tk.RIGHT)

        self.log_text = scrolledtext.ScrolledText(main, height=18, state=tk.DISABLED, wrap=tk.WORD)
        self.log_text.pack(fill=tk.BOTH, expand=True)

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(POLL_MS, self._poll)

    # ---- log ----
    def _append(self, line: str):
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, line + "\n")
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _echo(self, line, flush=True):
        """Thread-safe log sink for ScoutBot."""
        self.messages.put(("log", line))

    # ---- run control ----
    def start(self, dry_run: bool):
        if self.worker is not None and self.worker.is_alive():
            return
        try:
            slots = parse_slots(self.slots_var.get())
        except ValueError as exc:
            messagebox.showerror(APP_TITLE, f"Hero slots: {exc}")
            return
        text = self.max_resets_var.get().strip()
        try:
            max_resets = int(text) if text else 99
            if max_resets < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror(APP_TITLE, "Max resets per run must be a whole number (0 or more).")
            return
        if not dry_run and not is_admin():
            messagebox.showwarning(
                APP_TITLE,
                "Windows blocks simulated clicks from a normal process.\n"
                "Close this window and start it again with 'Run as administrator'.",
            )
            return
        try:
            GameWindow()  # tell the user now when the game is closed or has the wrong size
        except BotError as exc:
            messagebox.showwarning(APP_TITLE, str(exc))
            return
        allow_reset = self.reset_var.get()
        self.out_dir = Path(tempfile.gettempdir()) / "gem_scout_bot" / time.strftime("%Y%m%d-%H%M%S")
        self.stop_event.clear()
        self.scan_button.configure(state=tk.DISABLED)
        self.start_button.configure(state=tk.DISABLED)
        self.stop_button.configure(state=tk.NORMAL)
        self.status_var.set(
            "Scanning the screen..." if dry_run else "Running. Do not use the mouse until the run stops."
        )
        self.worker = threading.Thread(
            target=self._work, args=(slots, dry_run, allow_reset, max_resets), daemon=True
        )
        self.worker.start()

    def _work(self, slots, dry_run, allow_reset, max_resets):
        code = 1
        try:
            window = GameWindow()
            bot = ScoutBot(
                window,
                self.out_dir,
                dry_run=dry_run,
                echo=self._echo,
                allow_reset=allow_reset,
                max_resets=max_resets,
                should_stop=self.stop_event.is_set,
            )
            code = bot.run(slots)
            if self.stop_event.is_set():
                message = "Stopped by user."
            elif code == 0:
                message = "Scan done." if dry_run else "Done. The output folder has the log and screenshots."
            else:
                message = "The run stopped with an error; see the log."
        except StopRequested:
            self.messages.put(("log", "stopped by user (before the next click)"))
            message = "Stopped by user."
            code = 0
        except BotError as exc:
            self.messages.put(("log", f"error: {exc}"))
            message = "Could not run; see the log."
        except Exception as exc:  # keep the window usable on an unexpected error
            self.messages.put(("log", f"error: {type(exc).__name__}: {exc}"))
            message = "The run stopped with an error; see the log."
        self.messages.put(("done", code, message))

    def request_stop(self):
        if self.worker is not None and self.worker.is_alive():
            self.stop_event.set()
            self.stop_button.configure(state=tk.DISABLED)
            self.status_var.set("Stopping...")

    def _poll(self):
        try:
            while True:
                kind, *rest = self.messages.get_nowait()
                if kind == "log":
                    self._append(rest[0])
                elif kind == "done":
                    message = rest[1]
                    self._append(message)
                    self.status_var.set(message)
                    self.scan_button.configure(state=tk.NORMAL)
                    self.start_button.configure(state=tk.NORMAL)
                    self.stop_button.configure(state=tk.DISABLED)
        except queue.Empty:
            pass
        self.root.after(POLL_MS, self._poll)

    def open_folder(self):
        if self.out_dir is None or not self.out_dir.exists():
            messagebox.showinfo(APP_TITLE, "No run yet. Start a scan or a run first.")
            return
        os.startfile(str(self.out_dir))

    def on_close(self):
        if self.worker is not None and self.worker.is_alive():
            if not messagebox.askyesno(APP_TITLE, "A run is in progress. Stop it and close the window?"):
                return
            self.stop_event.set()
            self.status_var.set("Stopping...")
            self.root.update_idletasks()
            # Let the worker finish its current step (a click takes under 0.1 s)
            # before the window and the process go away.
            self.worker.join(timeout=6.0)
        self.root.destroy()


def self_test(out_path: str) -> int:
    """Check the bundled templates, the window and the game window; write a report."""
    lines: list[str] = []
    code = 1
    try:
        screen = vision.Screen()
        lines.append(f"templates: {len(screen.refs)} loaded from {vision.TEMPLATE_DIR}")
        root = tk.Tk()
        root.withdraw()
        ScoutBotApp(root)
        root.update()
        root.destroy()
        lines.append("window: ok")
        window = GameWindow()
        lines.append(f"game window: {window.width}x{window.height}")
        lines.append(f"administrator: {is_admin()}")
        code = 0
    except Exception as exc:
        lines.append(f"error: {type(exc).__name__}: {exc}")
    Path(out_path).write_text("\n".join(lines), encoding="utf-8")
    return code


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in argv:
        index = argv.index("--self-test")
        out = argv[index + 1] if index + 1 < len(argv) else str(Path(tempfile.gettempdir()) / "scout_bot_self_test.txt")
        return self_test(out)
    make_dpi_aware()
    root = tk.Tk()
    ScoutBotApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
