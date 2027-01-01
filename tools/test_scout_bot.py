"""Unit checks for tools/scout_bot (screen reading with reference crops)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from scout_bot import bot as bot_module  # noqa: E402
from scout_bot import vision  # noqa: E402


def blank() -> Image.Image:
    return Image.new("RGB", (vision.BASE_W, vision.BASE_H), (0, 0, 0))


def paste_ref(image: Image.Image, name: str) -> None:
    box = vision.Screen().box(name)
    ref = Image.open(vision.TEMPLATE_DIR / f"{name}.png").convert("RGB")
    image.paste(ref, box[:2])


class VisionTests(unittest.TestCase):
    def setUp(self):
        self.screen = vision.Screen()

    def test_templates_match_their_boxes(self):
        for name in vision.TEMPLATE_NAMES:
            box = self.screen.box(name)
            ref = Image.open(vision.TEMPLATE_DIR / f"{name}.png")
            self.assertEqual(ref.size, (box[2] - box[0], box[3] - box[1]), name)

    def test_blank_screen_is_unknown(self):
        self.assertEqual(self.screen.classify(blank()), "unknown")
        self.assertIsNone(self.screen.read_tries(blank()))
        self.assertEqual(self.screen.locked_helpers(blank()), [False, False, False])
        self.assertFalse(self.screen.row1_selected(blank()))
        self.assertIsNone(self.screen.selected_slot(blank()))

    def test_scout_screen(self):
        image = blank()
        paste_ref(image, "scout_title")
        paste_ref(image, "vis_icon")
        self.assertEqual(self.screen.classify(image), "scout")

    def test_helper_popup(self):
        image = blank()
        paste_ref(image, "helper_title")
        paste_ref(image, "confirm")
        self.assertEqual(self.screen.classify(image), "helper_popup")

    def test_dialogue(self):
        image = blank()
        paste_ref(image, "next")
        self.assertEqual(self.screen.classify(image), "dialogue")

    def test_reset_prompt(self):
        image = blank()
        paste_ref(image, "reset_prompt")
        paste_ref(image, "cancel")
        self.assertEqual(self.screen.classify(image), "reset_prompt")

    def test_all_used_popup(self):
        image = blank()
        paste_ref(image, "all_used_text")
        paste_ref(image, "all_used_ok")
        self.assertEqual(self.screen.classify(image), "all_used")

    def test_read_tries_for_each_state(self):
        for used in range(vision.TRIES_COUNT):
            image = blank()
            paste_ref(image, f"tries{used}")
            self.assertEqual(self.screen.read_tries(image), used)

    def test_locked_helpers(self):
        image = blank()
        box = self.screen.box("lock")
        ref = Image.open(vision.TEMPLATE_DIR / "lock.png").convert("RGB")
        for index, (base_x, base_y) in enumerate(vision.LOCK_BOXES):
            # Offset one padlock as on the live screen to test the small search.
            image.paste(ref, (base_x + (index % 2) * 3, base_y))
        self.assertEqual(self.screen.locked_helpers(image), [True, True, True])

    def test_row1_selected_needs_gold_border(self):
        image = blank()
        self.assertFalse(self.screen.row1_selected(image))
        x0, y0, x1, y1 = vision.ROW1_BORDER
        ImageDraw.Draw(image).rectangle((x0, y0 + 4, x1 - 1, y0 + 10), fill=(190, 150, 70))
        self.assertTrue(self.screen.row1_selected(image))

    def test_only_next_point_is_inside_instant_hire(self):
        x0, y0, x1, y1 = vision.INSTANT_HIRE_RECT

        def inside(point):
            return x0 <= point[0] <= x1 and y0 <= point[1] <= y1

        self.assertTrue(inside(vision.NEXT_POINT))
        for name in (
            "PERSUADE_POINT",
            "ROW1_POINT",
            "CONFIRM_POINT",
            "CANCEL_POINT",
            "RESET_CONFIRM_POINT",
            "OK_POINT",
        ):
            self.assertFalse(inside(getattr(vision, name)), name)
        for slot in vision.SLOTS:
            self.assertFalse(inside((vision.slot_center(slot), vision.SLOT_Y)), slot)

    def test_selected_slot_for_each_portrait(self):
        for slot in vision.SLOTS:
            image = blank()
            centre = vision.slot_center(slot)
            left = round(centre - 119)
            ImageDraw.Draw(image).rectangle(
                (left, 1309, left + 237, 1546), outline=(125, 250, 50), width=3
            )
            self.assertEqual(self.screen.selected_slot(image), slot)


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += max(0.0, seconds)

    def strftime(self, _fmt):
        return "time"


def _scout_frame(tries: int, slot: int) -> Image.Image:
    image = blank()
    paste_ref(image, "scout_title")
    paste_ref(image, "vis_icon")
    paste_ref(image, f"tries{tries}")
    left = round(vision.slot_center(slot) - 119)
    ImageDraw.Draw(image).rectangle((left, 1309, left + 237, 1546), outline=(125, 250, 50), width=3)
    return image


def _popup_frame(selected: bool) -> Image.Image:
    image = blank()
    paste_ref(image, "helper_title")
    paste_ref(image, "confirm")
    if selected:
        x0, y0, x1, y1 = vision.ROW1_BORDER
        ImageDraw.Draw(image).rectangle((x0, y0 + 4, x1 - 1, y0 + 10), fill=(190, 150, 70))
    return image


def _dialogue_frame() -> Image.Image:
    image = blank()
    paste_ref(image, "next")
    return image


def _reset_frame() -> Image.Image:
    image = blank()
    paste_ref(image, "reset_prompt")
    paste_ref(image, "cancel")
    return image


def _all_used_frame() -> Image.Image:
    image = blank()
    paste_ref(image, "all_used_text")
    paste_ref(image, "all_used_ok")
    return image


class FakeGame:
    """Scripted stand-in for the game window: it reacts to the bot's clicks."""

    scale = 1.0

    def __init__(
        self,
        slot=9,
        tries=0,
        tickets=0,
        next_clicks=2,
        success_on_try=None,
        success_moves_slot=None,
    ):
        self.slot = slot
        self.tries = tries
        self.tickets = tickets
        self.next_clicks = next_clicks
        self.success_on_try = success_on_try
        self.success_moves_slot = success_moves_slot
        self.state = "scout"
        self.row_selected = False
        self.next_left = 0
        self.pending_success = False
        self.clicks = []
        self.resets = 0
        self.try_count = 0
        self._frames = {}

    def focus(self):
        return True

    def grab(self):
        key = (self.state, self.tries, self.slot, self.row_selected)
        if key not in self._frames:
            if self.state == "scout":
                self._frames[key] = _scout_frame(self.tries, self.slot)
            elif self.state == "popup":
                self._frames[key] = _popup_frame(self.row_selected)
            elif self.state == "dialogue":
                self._frames[key] = _dialogue_frame()
            elif self.state == "reset_prompt":
                self._frames[key] = _reset_frame()
            elif self.state == "all_used":
                self._frames[key] = _all_used_frame()
            else:
                self._frames[key] = blank()  # unknown screen
        return self._frames[key]

    def click(self, base_x, base_y):
        point = (round(base_x), round(base_y))
        self.clicks.append(point)
        if self.state == "scout" and point == vision.PERSUADE_POINT:
            if self.tries < 3:
                self.state = "popup"
                self.row_selected = False
            elif self.tickets > 0:
                self.state = "reset_prompt"
            else:
                self.state = "all_used"
            return
        if self.state == "popup":
            if point == vision.ROW1_POINT:
                self.row_selected = True
            elif point == vision.CONFIRM_POINT and self.row_selected:
                self.try_count += 1
                self.next_left = self.next_clicks
                self.pending_success = self.try_count == self.success_on_try
                self.state = "dialogue"
            return
        if self.state == "dialogue" and point == vision.NEXT_POINT:
            self.next_left -= 1
            if self.next_left <= 0:
                self.tries += 1
                if self.pending_success and self.success_moves_slot is not None:
                    self.slot = self.success_moves_slot
                self.pending_success = False
                self.state = "scout"
            return
        if self.state == "reset_prompt" and point == vision.RESET_CONFIRM_POINT:
            if self.tickets > 0:
                self.tickets -= 1
                self.resets += 1
                self.tries = 0
                self.state = "scout"
            else:
                self.state = "all_used"
            return
        if self.state == "all_used" and point == vision.OK_POINT:
            self.state = "scout"


class FakeGameRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _run(self, game, **kwargs):
        with mock.patch.object(bot_module, "time", FakeClock()):
            bot = bot_module.ScoutBot(game, Path(self.tmp.name), echo=lambda *a, **k: None, **kwargs)
            code = bot.run((game.slot,))
        log_text = (Path(self.tmp.name) / "run.log").read_text(encoding="utf-8")
        return code, log_text

    def _assert_no_instant_hire_click(self, game):
        x0, y0, x1, y1 = vision.INSTANT_HIRE_RECT
        for point in game.clicks:
            if x0 <= point[0] <= x1 and y0 <= point[1] <= y1:
                self.assertEqual(point, vision.NEXT_POINT)

    def test_uses_tries_and_blue_tickets_until_empty(self):
        game = FakeGame(slot=9, tries=0, tickets=2, next_clicks=2)
        code, log_text = self._run(game, allow_reset=True)
        self.assertEqual(code, 0)
        self.assertEqual(game.tickets, 0)
        self.assertEqual(game.resets, 2)
        self.assertEqual(game.try_count, 9)
        self.assertEqual(game.tries, 3)
        self.assertEqual(game.clicks.count(vision.OK_POINT), 1)
        self._assert_no_instant_hire_click(game)
        self.assertIn("blue tickets used up", log_text)
        self.assertIn("blue tickets used up", log_text.split("summary:")[-1])

    def test_no_blue_tickets_shows_all_used_popup_and_closes_it(self):
        game = FakeGame(slot=9, tries=3, tickets=0)
        code, log_text = self._run(game, allow_reset=True)
        self.assertEqual(code, 0)
        self.assertEqual(game.resets, 0)
        self.assertEqual(game.try_count, 0)
        self.assertEqual(game.clicks, [vision.PERSUADE_POINT, vision.OK_POINT])
        self.assertEqual(game.state, "scout")
        self.assertIn("all persuade attempts are used", log_text)
        self.assertIn("blue tickets used up", log_text)

    def test_without_reset_flag_a_3_of_3_hero_is_skipped(self):
        game = FakeGame(slot=9, tries=3, tickets=5)
        code, _ = self._run(game)
        self.assertEqual(code, 0)
        self.assertEqual(game.clicks, [])
        self.assertEqual(game.tickets, 5)

    def test_max_resets_limit_is_not_an_error(self):
        game = FakeGame(slot=9, tries=3, tickets=5, next_clicks=2)
        code, log_text = self._run(game, allow_reset=True, max_resets=1)
        self.assertEqual(code, 0)
        self.assertEqual(game.resets, 1)
        self.assertEqual(game.tickets, 4)
        self.assertEqual(game.try_count, 3)
        self.assertEqual(game.tries, 3)
        self.assertIn("reset limit reached", log_text)
        self.assertIn("reset limit reached", log_text.split("summary:")[-1])

    def test_stop_request_before_start_spends_nothing(self):
        game = FakeGame(slot=9, tries=0, tickets=2)
        with self.assertRaises(bot_module.StopRequested):
            self._run(game, allow_reset=True, should_stop=lambda: True)
        self.assertEqual(game.clicks, [])
        self.assertEqual(game.try_count, 0)
        self.assertEqual(game.tickets, 2)

    def test_stop_request_stops_before_the_next_click(self):
        game = FakeGame(slot=9, tries=0, tickets=2)
        with self.assertRaises(bot_module.StopRequested):
            self._run(game, allow_reset=True, should_stop=lambda: len(game.clicks) >= 1)
        self.assertEqual(game.clicks, [vision.PERSUADE_POINT])
        self.assertEqual(game.try_count, 0)
        self.assertEqual(game.tickets, 2)

    def test_third_try_success_that_moves_the_slot_spends_no_ticket(self):
        game = FakeGame(slot=9, tries=2, tickets=5, next_clicks=2, success_on_try=1, success_moves_slot=8)
        code, log_text = self._run(game, allow_reset=True)
        self.assertEqual(code, 0)
        self.assertEqual(game.resets, 0)
        self.assertEqual(game.tickets, 5)
        self.assertEqual(game.try_count, 1)
        self.assertEqual(game.slot, 8)
        self.assertNotIn(vision.RESET_CONFIRM_POINT, game.clicks)
        self.assertIn("selection moved", log_text)


if __name__ == "__main__":
    unittest.main()
