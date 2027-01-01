"""Scout screen automation for Granado Espada M.

What it does
------------
1. Clicks each portrait in the Scout list (bottom bar) and reads the right panel.
2. Skips a hero when a helper circle shows the padlock (helper not owned) or when
   the hero has no Persuade tries left (x/3 counts tries used, 3/3 = used up).
3. For the other heroes it presses Persuade, selects the first Helper row,
   presses Confirm and advances the dialogue with Next until the Scout screen
   returns. It repeats until the hero reaches 3/3 tries used.
4. With ``--reset`` it then answers the "Would you like to reset persuade
   attempts?" Notification with Confirm. That spends one blue ticket (Hero
   Persuasion Reset Ticket), sets the hero back to 0/3 tries, and the tool
   continues with the next tries. When no blue ticket is left, the game shows
   "All persuade attempts have been used." with one Confirm button; the tool
   closes that popup and stops the hero. It also stops a hero after
   ``--max-resets`` resets.

Tickets (top bar)
-----------------
* Blue ticket: VERIFIED live - Confirm on the reset prompt changes the blue
  counter (9 -> 8) and sets the hero to 0/3 tries. Item data names the reset
  item "Hero Persuasion Reset Ticket" ("resets the number of Hero persuade
  attempts"). Spent only with ``--reset``.
* Yellow ticket: INFERRED, not tested. The counter is 0. Item data has a second
  item "Hero Persuasion Ticket" ("can be used to attempt to persuade a Hero";
  tutorial: "persuade by using Persuade Tickets instead of Vis"); that item may
  be the yellow icon. The tool stops and saves a screenshot on any unknown
  dialog, so it never spends this ticket by accident.

Safety
------
* It never clicks the Instant Hire box. The only click whose base point lies in
  that box is Next, and Next is pressed only while the dialogue screen is
  detected (Next reference matches) and the Scout screen is not shown.
* Without ``--reset`` it never confirms the "reset persuade attempts?" prompt
  (no blue ticket is spent); it presses Cancel and stops.
* Every click is checked against the expected screen state first.

Usage
-----
    python tools/scout_bot --dry-run                    # read the current screen only, no clicks
    python tools/scout_bot --elevate --reset --slots 9  # UAC prompt, then use Jane's tries and blue tickets
    python tools/scout_bot --elevate                    # tries only, no reset tickets
    python tools/scout_bot                              # run from an Administrator terminal
    python tools/scout_bot/gui.py                       # simple window (or the built dist/ScoutBot.exe)

Windows blocks simulated mouse input to the game from a normal (non-admin)
process, so a live run needs an Administrator process.
"""
from __future__ import annotations

import argparse
import ctypes
import os
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

from PIL import ImageGrab

from . import vision

WINDOW_TITLE = "Granado Espada M"
MAX_NEXT_CLICKS = 30


class BotError(RuntimeError):
    pass


class StopRequested(Exception):
    """The caller asked the bot to stop (the Stop button of the window).

    Raised before the next click, so the bot stops without a half-finished step.
    """


def _user32():
    return ctypes.windll.user32


def is_admin() -> bool:
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def make_dpi_aware():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


class GameWindow:
    """The Granado Espada M client window."""

    def __init__(self, title: str = WINDOW_TITLE):
        if os.name != "nt":
            raise BotError("this tool runs on Windows only")
        self.title = title
        self.hwnd = self._find_window(title)
        if not self.hwnd:
            raise BotError(f'game window "{title}" was not found; open the game first')
        self.origin = (0, 0)
        self.width = 0
        self.height = 0
        self.scale = 1.0
        self.refresh()

    @staticmethod
    def _find_window(title: str):
        user32 = _user32()
        found = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def _callback(hwnd, _):
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                buffer = ctypes.create_unicode_buffer(length + 2)
                user32.GetWindowTextW(hwnd, buffer, length + 2)
                if title.lower() in buffer.value.lower():
                    found.append(hwnd)
            return True

        user32.EnumWindows(_callback, 0)
        return found[0] if found else None

    def refresh(self):
        user32 = _user32()
        if not user32.IsWindow(self.hwnd):
            raise BotError("the game window was closed")
        point = wintypes.POINT(0, 0)
        user32.ClientToScreen(self.hwnd, ctypes.byref(point))
        rect = wintypes.RECT()
        user32.GetClientRect(self.hwnd, ctypes.byref(rect))
        self.origin = (point.x, point.y)
        self.width = rect.right - rect.left
        self.height = rect.bottom - rect.top
        self.scale = self.width / vision.BASE_W
        expected_height = vision.BASE_H * self.scale
        if self.width < 800 or abs(self.height - expected_height) > max(6.0, expected_height * 0.01):
            raise BotError(
                f"game client is {self.width}x{self.height}; this tool is calibrated for the "
                "2880x1558 client (same shape). Resize the game window and start again."
            )

    def grab(self):
        self.refresh()
        box = (self.origin[0], self.origin[1], self.origin[0] + self.width, self.origin[1] + self.height)
        return ImageGrab.grab(bbox=box, all_screens=True).convert("RGB")

    def focus(self) -> bool:
        user32 = _user32()
        if user32.GetForegroundWindow() == self.hwnd:
            return True
        kernel32 = ctypes.windll.kernel32
        current = kernel32.GetCurrentThreadId()
        foreground = user32.GetForegroundWindow()
        foreground_thread = user32.GetWindowThreadProcessId(foreground, None) if foreground else 0
        target_thread = user32.GetWindowThreadProcessId(self.hwnd, None)
        user32.AttachThreadInput(current, foreground_thread, True)
        user32.AttachThreadInput(current, target_thread, True)
        try:
            user32.ShowWindow(self.hwnd, 9)  # SW_RESTORE
            user32.BringWindowToTop(self.hwnd)
            user32.SetForegroundWindow(self.hwnd)
            user32.SetActiveWindow(self.hwnd)
            user32.SetFocus(self.hwnd)
        finally:
            user32.AttachThreadInput(current, foreground_thread, False)
            user32.AttachThreadInput(current, target_thread, False)
        time.sleep(0.3)
        return user32.GetForegroundWindow() == self.hwnd

    def click(self, base_x: float, base_y: float, hold: float = 0.07, settle: float = 0.5):
        """Click a point given in base (2880x1558) pixels."""
        user32 = _user32()
        self.refresh()
        self.focus()
        x = self.origin[0] + round(base_x * self.scale)
        y = self.origin[1] + round(base_y * self.scale)
        user32.SetCursorPos(x, y)
        time.sleep(0.06)
        user32.mouse_event(0x0001, 1, 0, 0, 0)  # tiny move so the game sees a mouse move
        time.sleep(0.05)
        user32.mouse_event(0x0001, -1, 0, 0, 0)
        time.sleep(0.12)
        user32.mouse_event(0x0002, 0, 0, 0, 0)  # left button down
        try:
            time.sleep(hold)
        finally:
            user32.mouse_event(0x0004, 0, 0, 0, 0)  # left button up
        time.sleep(settle)


class ScoutBot:
    def __init__(
        self,
        window: GameWindow,
        out_dir: Path,
        dry_run: bool = False,
        echo=print,
        allow_reset: bool = False,
        max_resets: int = 99,
        should_stop=None,
    ):
        self.window = window
        self.out_dir = Path(out_dir)
        self.dry_run = dry_run
        self.echo = echo
        self.allow_reset = allow_reset
        self.max_resets = max(0, int(max_resets))
        self.should_stop = should_stop
        self.screen = vision.Screen(scale=window.scale)
        self.log_path = self.out_dir / "run.log"

    def _check_stop(self):
        if self.should_stop is not None and self.should_stop():
            raise StopRequested()

    # ---- logging / saving ----
    def log(self, message: str):
        line = time.strftime("%H:%M:%S ") + message
        self.echo(line, flush=True)
        try:
            with open(self.log_path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            pass

    def save(self, image, name: str):
        self.out_dir.mkdir(parents=True, exist_ok=True)
        path = self.out_dir / name
        if name.lower().endswith(".jpg"):
            image.save(path, quality=88)
        else:
            image.save(path)
        self.log(f"saved {path}")
        return path

    # ---- screen helpers ----
    def state(self, image) -> str:
        return self.screen.classify(image)

    def grab_state(self):
        image = self.window.grab()
        return image, self.state(image)

    def wait_state(self, wanted, timeout: float = 5.0):
        wanted = (wanted,) if isinstance(wanted, str) else tuple(wanted)
        deadline = time.monotonic() + timeout
        image, state = self.grab_state()
        while state not in wanted and time.monotonic() < deadline:
            self._check_stop()
            time.sleep(0.35)
            image, state = self.grab_state()
        return image, state

    @staticmethod
    def _in_instant_hire(x: float, y: float) -> bool:
        x0, y0, x1, y1 = vision.INSTANT_HIRE_RECT
        return x0 <= x <= x1 and y0 <= y <= y1

    def click_checked(self, name: str, point, expected_state: str, allow_instant_hire: bool = False):
        """Click a base-pixel point only when the screen shows the expected state."""
        self._check_stop()
        _, state = self.grab_state()
        if state != expected_state:
            # Another window (for example the console) may cover the game: raise it and look again.
            self.window.focus()
            time.sleep(0.4)
            _, state = self.grab_state()
        if state != expected_state:
            raise BotError(f"{name}: screen is {state!r}, expected {expected_state!r}; click skipped")
        if self._in_instant_hire(*point):
            if not allow_instant_hire or state != "dialogue":
                raise BotError(f"{name}: refused click inside the Instant Hire box")
        self.log(f"click {name} at {point} (screen {state})")
        self.window.click(point[0], point[1])

    # ---- hero scan ----
    def _settled_on_slot(self, slot: int) -> bool:
        """Wait for the Scout screen and check that the selection border is on the slot."""
        _, state = self.wait_state("scout", timeout=8.0)
        if state != "scout":
            return False
        time.sleep(0.9)  # the right panel refreshes with the hero model
        image, state = self.grab_state()
        return state == "scout" and self.screen.selected_slot(image) == slot

    def select_slot(self, slot: int) -> bool:
        """Click a Scout list portrait and wait until the selection border is on it."""
        point = (vision.slot_center(slot), vision.SLOT_Y)
        for attempt in range(1, 4):
            self._check_stop()
            image, state = self.wait_state("scout", timeout=8.0)
            if state != "scout":
                self.save(image, "slot_not_scout.png")
                self.log(f"slot {slot}: screen is {state!r}, not the Scout screen")
                return False
            if self.screen.selected_slot(image) == slot and self._settled_on_slot(slot):
                # No click needed: this portrait is already selected.
                return True
            try:
                self.click_checked("slot", point, "scout")
            except BotError as exc:
                self.log(str(exc))
                return False
            deadline = time.monotonic() + 2.5
            while time.monotonic() < deadline:
                self._check_stop()
                time.sleep(0.3)
                image = self.window.grab()
                if self.state(image) == "scout" and self.screen.selected_slot(image) == slot:
                    if self._settled_on_slot(slot):
                        return True
                    break
            self.log(f"slot {slot}: selection not confirmed (try {attempt})")
        return False

    def read_panel(self):
        """Return the frame and {'tries': int|None, 'locked': [bool, bool, bool]}."""
        deadline = time.monotonic() + 4.0
        image = self.window.grab()
        while True:
            self._check_stop()
            if self.state(image) == "scout":
                tries = self.screen.read_tries(image)
                if tries is not None:
                    return image, {"tries": tries, "locked": self.screen.locked_helpers(image)}
            if time.monotonic() > deadline:
                return image, {"tries": None, "locked": [False, False, False]}
            time.sleep(0.35)
            image = self.window.grab()

    # ---- one Persuade try ----
    def attempt(self):
        """Press Persuade, pick helper row 1, Confirm, and click Next to the end.

        Returns (kind, detail):
          'finished'     detail = {'steps', 'image', 'last_dialogue'}
          'reset_prompt' detail = frame of the reset Notification
          'no_dialogue'  detail = frame (back on the Scout screen, no try spent)
          'unexpected'   detail = text (a screenshot is saved)
        """
        self._check_stop()
        self.click_checked("persuade", vision.PERSUADE_POINT, "scout")
        image, state = self.wait_state(("helper_popup", "reset_prompt"), timeout=4.5)
        if state == "reset_prompt":
            return "reset_prompt", image
        if state != "helper_popup":
            self.save(image, "unexpected_after_persuade.png")
            return "unexpected", f"screen after Persuade: {state}"

        row_ok = False
        for attempt_no in range(1, 3):
            self.click_checked("helper_row1", vision.ROW1_POINT, "helper_popup")
            deadline = time.monotonic() + 2.5
            while time.monotonic() < deadline:
                self._check_stop()
                time.sleep(0.3)
                image = self.window.grab()
                if self.state(image) == "helper_popup" and self.screen.row1_selected(image):
                    row_ok = True
                    break
            if row_ok:
                break
            self.log(f"helper row 1 not selected after click {attempt_no}")
        if not row_ok:
            self.save(image, "helper_row_not_selected.png")
            return "unexpected", "helper row 1 was not selected"

        self.click_checked("confirm", vision.CONFIRM_POINT, "helper_popup")

        # Wait for the dialogue to start (the screen fades for about 3 seconds).
        deadline = time.monotonic() + 9.0
        confirm_retries = 0
        while True:
            self._check_stop()
            time.sleep(0.55)
            image = self.window.grab()
            state = self.state(image)
            if state == "dialogue":
                break
            if state == "helper_popup" and confirm_retries < 2:
                confirm_retries += 1
                self.log("Helper popup is still open; clicking Confirm again")
                self.click_checked("confirm", vision.CONFIRM_POINT, "helper_popup")
                deadline = time.monotonic() + 9.0
            elif state == "scout":
                return "no_dialogue", image
            elif time.monotonic() > deadline:
                self.save(image, "dialogue_not_started.png")
                return "unexpected", f"dialogue did not start (screen: {state})"

        # Advance the dialogue with Next until the Scout screen comes back.
        steps = 0
        idle = 0
        last_dialogue = image
        while True:
            self._check_stop()
            if state == "dialogue":
                idle = 0
                last_dialogue = image
                if steps >= MAX_NEXT_CLICKS:
                    self.save(image, "dialogue_too_long.png")
                    return "unexpected", f"dialogue did not end after {MAX_NEXT_CLICKS} Next clicks"
                self.click_checked("next", vision.NEXT_POINT, "dialogue", allow_instant_hire=True)
                steps += 1
                time.sleep(0.85)
            else:
                if state == "scout":
                    return "finished", {"steps": steps, "image": image, "last_dialogue": last_dialogue}
                if state in ("helper_popup", "reset_prompt"):
                    self.save(image, "unexpected_during_dialogue.png")
                    return "unexpected", f"screen while the dialogue was running: {state}"
                idle += 1
                if idle > 22:
                    self.save(image, "dialogue_end_unknown.png")
                    return "unexpected", f"screen after the dialogue: {state}"
                time.sleep(0.7)
            image = self.window.grab()
            state = self.state(image)

    def persuade_hero(self, slot: int, tries: int):
        """Use the remaining tries of the selected hero. Returns (status, tries).

        status 'done'      all 3 tries are used
        status 'next_hero' nothing more to do on this hero (reset prompt cancelled)
        status 'stop'      unexpected screen; the run stops
        """
        while tries < 3:
            self._check_stop()
            self.log(f"slot {slot}: Persuade try {tries + 1} of 3")
            kind, detail = self.attempt()
            if kind == "reset_prompt":
                self.log("game asked to reset persuade attempts; pressing Cancel (no ticket is used here)")
                self.click_checked("cancel_reset", vision.CANCEL_POINT, "reset_prompt")
                time.sleep(0.8)
                image, state = self.grab_state()
                if state == "scout":
                    new_tries = self.screen.read_tries(image)
                    if new_tries is not None:
                        return "next_hero", new_tries
                self.save(image, "after_cancel_reset.png")
                return "stop", tries
            if kind == "no_dialogue":
                self.save(detail, "confirm_without_dialogue.png")
                return "stop", tries
            if kind != "finished":
                self.log(f"slot {slot}: stopped: {detail}")
                return "stop", tries

            image = detail["image"]
            new_tries = self.screen.read_tries(image)
            self.log(f"slot {slot}: dialogue done after {detail['steps']} Next clicks; tries now {new_tries}/3")
            if new_tries is None:
                self.save(image, "tries_unreadable.png")
                return "stop", tries
            if new_tries != tries + 1:
                self.save(detail["last_dialogue"], "possible_success_dialogue.png")
                self.save(image, "possible_success_screen.png")
                self.log(f"slot {slot}: tries went {tries} -> {new_tries}; stopping (possible success or changed screen)")
                return "stop", tries
            tries = new_tries
            if self.screen.selected_slot(image) != slot:
                self.save(image, "selection_changed.png")
                self.log(f"slot {slot}: selection moved to slot {self.screen.selected_slot(image)}; stopping")
                return "stop", tries
            if tries >= 3:
                self.log(f"slot {slot}: all 3 tries are used")
                return "done", tries
            time.sleep(0.6)
        return "done", tries

    def reset_hero(self, slot: int) -> str:
        """Spend one blue Hero Persuasion Reset Ticket on the selected hero (3/3 -> 0/3).

        Returns 'reset', 'no_tickets' (the game offered no reset and the popup was closed) or 'stop'.
        """
        self._check_stop()
        image, state = self.grab_state()
        if state != "scout" or self.screen.selected_slot(image) != slot:
            self.save(image, "reset_wrong_screen.png")
            self.log(
                f"slot {slot}: slot {self.screen.selected_slot(image)} is selected instead (screen {state}); no reset"
            )
            return "stop"
        self.log(f"slot {slot}: tries are used up; asking the game to reset them (1 blue ticket)")
        try:
            self.click_checked("persuade_for_reset", vision.PERSUADE_POINT, "scout")
        except BotError as exc:
            self.log(str(exc))
            return "stop"
        image, state = self.wait_state(("reset_prompt", "all_used", "helper_popup"), timeout=4.5)
        if state == "all_used":
            self.save(image, "all_attempts_used.png")
            self.log(f"slot {slot}: game says all persuade attempts are used and offers no reset (blue tickets used up)")
            try:
                self.click_checked("dismiss_all_used", vision.OK_POINT, "all_used")
            except BotError as exc:
                self.log(str(exc))
                return "stop"
            _, state = self.wait_state("scout", timeout=4.0)
            return "no_tickets" if state == "scout" else "stop"
        if state != "reset_prompt":
            self.save(image, "reset_prompt_missing.png")
            self.log(f"slot {slot}: no reset prompt after Persuade (screen: {state}); stopping")
            return "stop"
        try:
            self.click_checked("reset_confirm", vision.RESET_CONFIRM_POINT, "reset_prompt")
        except BotError as exc:
            self.log(str(exc))
            return "stop"
        deadline = time.monotonic() + 7.0
        unchanged = 0
        while time.monotonic() < deadline:
            self._check_stop()
            time.sleep(0.5)
            image = self.window.grab()
            if self.state(image) != "scout":
                continue
            tries = self.screen.read_tries(image)
            if tries is None:
                continue
            if tries < 3:
                self.log(f"slot {slot}: reset done, tries now {tries}/3")
                self.save(image, "after_reset.jpg")
                return "reset"
            unchanged += 1
            if unchanged >= 2:
                self.save(image, "reset_no_effect.png")
                self.log(f"slot {slot}: tries are still {tries}/3 after Confirm; stopping (no blue ticket was spent?)")
                return "stop"
        image = self.window.grab()
        self.save(image, "reset_result_unknown.png")
        self.log(f"slot {slot}: screen after the reset is {self.state(image)!r}; stopping")
        return "stop"

    # ---- main loop ----
    def report_current(self, image, state: str) -> int:
        self.log(f"screen: {state}")
        if state == "scout":
            self.log(f"selected slot: {self.screen.selected_slot(image)}")
            self.log(f"tries used: {self.screen.read_tries(image)}/3")
            self.log(f"helper circles locked: {self.screen.locked_helpers(image)}")
        return 0

    def run(self, slots=None) -> int:
        slots = tuple(slots) if slots else vision.SLOTS
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.log(f"output folder: {self.out_dir}")
        # Bring the game above the console window that started this tool, then read the screen.
        self.window.focus()
        time.sleep(0.4)
        image, state = self.grab_state()
        if self.dry_run:
            return self.report_current(image, state)
        if state != "scout":
            self.save(image, "start_screen.png")
            self.log(f"start screen is {state!r}; open the Scout screen and start again")
            return 1

        results = []
        resets_total = 0
        for slot in slots:
            self._check_stop()
            if not self.select_slot(slot):
                self.log(f"slot {slot}: could not select this portrait; skipped")
                results.append((slot, "not selected"))
                continue
            image, panel = self.read_panel()
            self.save(image, f"slot{slot}_scout.jpg")
            locked = panel["locked"]
            tries = panel["tries"]
            owned = 3 - sum(locked)
            resets_allowed = self.allow_reset and resets_total < self.max_resets
            if tries is None:
                reason = "could not read the tries counter"
            elif any(locked):
                reason = f"helper locked ({owned}/3 helpers owned)"
            elif tries >= 3 and not resets_allowed:
                reason = "no tries left (3/3)"
            else:
                reason = ""
            if reason:
                self.log(f"slot {slot}: SKIP - {reason}")
                results.append((slot, f"skipped: {reason}"))
                continue
            self.log(f"slot {slot}: helpers {owned}/3 owned, tries {tries}/3 - starting")
            status = "done"
            hero_resets = 0
            while True:
                if tries < 3:
                    status, tries = self.persuade_hero(slot, tries)
                    if status != "done":
                        break
                if not self.allow_reset:
                    break
                if resets_total >= self.max_resets:
                    self.log(f"reset limit reached ({self.max_resets}); leaving this hero")
                    status = "limit"
                    break
                reset_result = self.reset_hero(slot)
                if reset_result == "no_tickets":
                    status = "no_tickets"
                    break
                if reset_result != "reset":
                    status = "stop"
                    break
                resets_total += 1
                hero_resets += 1
                image, state = self.grab_state()
                new_tries = self.screen.read_tries(image) if state == "scout" else None
                if state != "scout" or new_tries is None or new_tries >= 3 or self.screen.selected_slot(image) != slot:
                    self.save(image, "after_reset_check.png")
                    self.log(f"slot {slot}: unexpected screen after reset ({state}, tries {new_tries}); stopping")
                    status = "stop"
                    break
                tries = new_tries
                self.log(f"slot {slot}: reset {resets_total} used; tries now {tries}/3 - continuing")
            if status == "stop":
                results.append((slot, f"stopped after {hero_resets} reset(s): unexpected screen, check the screenshots"))
                break
            if status == "no_tickets":
                results.append((slot, f"tries used, {hero_resets} reset(s), blue tickets used up"))
                continue
            if status == "limit":
                results.append((slot, f"tries used, {hero_resets} reset(s), reset limit reached"))
                continue
            results.append((slot, f"tries used, {hero_resets} reset(s)" if hero_resets else "tries used"))
        self.log("summary: " + "; ".join(f"slot {slot}: {text}" for slot, text in results))
        return 0


def parse_slots(text: str):
    if not text.strip():
        return None
    slots = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        number = int(part)
        if not 1 <= number <= 9:
            raise ValueError(f"slot {number} is outside 1-9")
        if number not in slots:
            slots.append(number)
    return tuple(slots)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="scout_bot",
        description="Granado Espada M Scout automation: Persuade tries on heroes whose helpers are all owned, never Instant Hire.",
    )
    parser.add_argument("--dry-run", action="store_true", help="read the current screen only; no clicks and no elevation needed")
    parser.add_argument("--elevate", action="store_true", help="relaunch as administrator (UAC prompt) so clicks reach the game")
    parser.add_argument("--reset", action="store_true", help="when a hero has 3/3 tries, spend a blue Hero Persuasion Reset Ticket and continue (default: stop at 3/3)")
    parser.add_argument("--max-resets", type=int, default=99, help="maximum number of reset tickets one run may spend (default: %(default)s)")
    parser.add_argument("--slots", default="", help="comma list of roster slots to check, default 1-9 (example: 1,7,9)")
    parser.add_argument("--out", default="", help="output folder for the log and screenshots (default: %%TEMP%%/gem_scout_bot/<time>)")
    parser.add_argument("--title", default=WINDOW_TITLE, help="game window title (default: %(default)s)")
    args = parser.parse_args(argv)

    if os.name != "nt":
        print("error: this tool supports Windows only", file=sys.stderr)
        return 2
    try:
        slots = parse_slots(args.slots)
    except ValueError as exc:
        parser.error(str(exc))

    if not args.dry_run and not is_admin():
        if not args.elevate:
            print(
                "error: Windows blocks simulated mouse input to the game from a normal process.\n"
                "Run the tool from an Administrator terminal, or add --elevate for a UAC prompt.",
                file=sys.stderr,
            )
            return 2
        raw = list(sys.argv[1:] if argv is None else argv)
        for index, item in enumerate(raw):
            # The elevated copy starts in the tools folder, so make --out absolute.
            if item == "--out" and index + 1 < len(raw):
                raw[index + 1] = str(Path(raw[index + 1]).resolve())
            elif item.startswith("--out="):
                raw[index] = "--out=" + str(Path(item[6:]).resolve())
        if "--elevate" not in raw:
            raw.append("--elevate")
        params = subprocess.list2cmdline(["-m", "scout_bot", *raw])
        tools_dir = str(Path(__file__).resolve().parent.parent)
        result = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, tools_dir, 1)
        if result <= 32:
            print("error: elevation was cancelled or failed", file=sys.stderr)
            return 2
        print("Started an elevated copy of the tool in a new window.")
        return 0

    make_dpi_aware()
    if args.out:
        out_dir = Path(args.out)
    else:
        out_dir = Path(tempfile.gettempdir()) / "gem_scout_bot" / time.strftime("%Y%m%d-%H%M%S")
    try:
        window = GameWindow(args.title)
        bot = ScoutBot(
            window,
            out_dir,
            dry_run=args.dry_run,
            allow_reset=args.reset,
            max_resets=args.max_resets,
        )
        return bot.run(slots)
    except BotError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
