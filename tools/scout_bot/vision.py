"""Screen reading for the Granado Espada M Scout screen.

Pillow only: no OCR and no numpy. Each check compares a fixed crop with a
reference picture in ``templates/`` and returns the mean absolute difference
(MAD, 0-255). A small MAD means "the same picture".

All coordinates are base pixels of the game client at 2880x1558. When the game
client has another size, coordinates and reference pictures are scaled by
``width / 2880``.

Facts measured on the live game (client 2880x1558):

* ``Persuade(x/3)`` counts tries USED: 0/3 = three tries left, 3/3 = none left
  (shown in red). Cost per try: 10,000 / 20,000 / 30,000 Vis.
* The right panel shows three helper circles. An owned helper shows a face; a
  helper that is not owned shows a padlock over a darkened face.
* The Helper popup lists four rows (three helpers + one base hero row). A
  clicked row gets a gold border; Confirm starts the dialogue with that hero.
* The dialogue has a ``Next`` button bottom-right. On the Scout screen the same
  pixels are inside the Instant Hire box, so Next is clicked only while the
  dialogue screen is detected.
* ``Persuade`` on a hero with 3/3 tries opens a "reset persuade attempts?"
  Notification with Cancel and Confirm. Confirm spends one blue ticket (Hero
  Persuasion Reset Ticket) and resets the hero to 0/3 tries. The tool presses
  it only when the run uses ``--reset``. With no blue ticket left, the same
  click opens a popup with one Confirm button: "All persuade attempts have
  been used." (state ``all_used``).
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

BASE_W, BASE_H = 2880, 1558


def _find_template_dir() -> Path:
    """templates/ next to this file, also inside a PyInstaller one-file exe."""
    here = Path(__file__).resolve().parent
    candidates = [here / "templates"]
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        candidates.append(Path(bundled) / "scout_bot" / "templates")
        candidates.append(Path(bundled) / "templates")
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[0]


TEMPLATE_DIR = _find_template_dir()

# Reference crops (left, top, right, bottom) in base pixels.
BOXES = {
    "scout_title": (130, 15, 480, 105),      # "Scout" header, top left
    "vis_icon": (2290, 920, 2355, 990),      # Vis icon inside the Persuade box
    "next": (2620, 1140, 2845, 1205),        # "Next" button of the dialogue
    "helper_title": (1215, 195, 1565, 280),  # "Helper" popup title
    "confirm": (1490, 1280, 1840, 1365),     # Confirm button of the Helper popup
    "reset_prompt": (1000, 720, 1880, 780),  # "Would you like to reset persuade attempts?"
    "cancel": (1025, 1055, 1430, 1165),      # Cancel button of the Notification
    "all_used_text": (1020, 710, 1860, 785),  # "All persuade attempts have been used."
    "all_used_ok": (1245, 1062, 1625, 1155),  # Confirm button of the "all used" popup
    "lock": (2338, 790, 2378, 836),          # Padlock of a locked helper circle
}
TRIES_BOX = (2565, 910, 2700, 968)           # "(x/3)" after the word Persuade
TRIES_COUNT = 4

# Top-left of the padlock search box for each of the three helper circles.
LOCK_BOXES = ((2338, 790), (2511, 790), (2684, 790))
LOCK_SEARCH_RADIUS = 4

# Top edge of the first Helper popup row; gold pixels here mean "row selected".
ROW1_BORDER = (598, 262, 2272, 276)

# Roster band (bottom bar) used to find the green selection border.
SLOT_BAND = (0, 1290, 2320, 1558)
SLOT_FIRST_CENTER = 140.5
SLOT_PITCH = 248.75
SLOT_Y = 1440
SLOTS = tuple(range(1, 10))

# Click points (base pixels).
PERSUADE_POINT = (2532, 966)
ROW1_POINT = (1435, 370)
CONFIRM_POINT = (1665, 1322)
NEXT_POINT = (2732, 1172)
CANCEL_POINT = (1227, 1110)
RESET_CONFIRM_POINT = (1655, 1110)  # Confirm of "Would you like to reset persuade attempts?"
OK_POINT = (1435, 1108)  # Confirm of the "All persuade attempts have been used." popup

# Instant Hire box on the Scout screen. Never click inside this rectangle.
INSTANT_HIRE_RECT = (2245, 1070, 2825, 1232)

# Reference picture names stored in templates/.
TEMPLATE_NAMES = (
    "scout_title",
    "vis_icon",
    "next",
    "helper_title",
    "confirm",
    "reset_prompt",
    "cancel",
    "all_used_text",
    "all_used_ok",
    "lock",
    "tries0",
    "tries1",
    "tries2",
    "tries3",
)

# MAD limits. On captured game frames the right state scores 0.0-5.2 and every
# other state scores 21 or more.
DIALOGUE_MAX = 12.0
HELPER_TITLE_MAX = 12.0
CONFIRM_MAX = 12.0
RESET_MAX = 10.0
SCOUT_MAX = 8.0
VIS_MAX = 10.0
TRIES_MAX = 3.0
TRIES_MARGIN = 3.0
LOCK_MAX = 26.0
ROW1_GOLD_MIN = 1000


def slot_center(slot: int) -> float:
    """X centre of a roster portrait (1..9) in base pixels."""
    return SLOT_FIRST_CENTER + (slot - 1) * SLOT_PITCH


def _crop_box(box, scale):
    x0, y0, x1, y1 = box
    return (round(x0 * scale), round(y0 * scale), round(x1 * scale), round(y1 * scale))


def _mad(a: Image.Image, b: Image.Image) -> float:
    stat = ImageStat.Stat(ImageChops.difference(a, b))
    return sum(stat.mean) / 3.0


class Screen:
    """Reference crops and the checks that use them."""

    def __init__(self, template_dir: Path | str = TEMPLATE_DIR, scale: float = 1.0):
        self.scale = float(scale)
        self.refs: dict[str, Image.Image] = {}
        for name in TEMPLATE_NAMES:
            ref = Image.open(Path(template_dir) / f"{name}.png").convert("RGB")
            box = self.box(name)
            size = (box[2] - box[0], box[3] - box[1])
            if ref.size != size:
                ref = ref.resize(size, Image.LANCZOS)
            self.refs[name] = ref

    # ---- basic crops ----
    def box(self, name: str):
        """Crop box of a reference name, scaled to the current client size."""
        if name.startswith("tries"):
            return _crop_box(TRIES_BOX, self.scale)
        return _crop_box(BOXES[name], self.scale)

    def diff(self, image: Image.Image, name: str) -> float:
        """MAD between the screen crop and the reference picture."""
        return _mad(image.crop(self.box(name)), self.refs[name])

    # ---- screen state ----
    def classify(self, image: Image.Image) -> str:
        """Return 'scout', 'helper_popup', 'dialogue', 'reset_prompt', 'all_used' or 'unknown'."""
        d_next = self.diff(image, "next")
        d_scout = self.diff(image, "scout_title")
        if d_next < DIALOGUE_MAX and d_scout > 20.0:
            return "dialogue"
        d_reset = self.diff(image, "reset_prompt")
        d_cancel = self.diff(image, "cancel")
        d_helper = self.diff(image, "helper_title")
        if d_reset < RESET_MAX and d_cancel < RESET_MAX and d_helper > 15.0:
            return "reset_prompt"
        if (
            self.diff(image, "all_used_text") < RESET_MAX
            and self.diff(image, "all_used_ok") < CONFIRM_MAX
            and d_helper > 15.0
        ):
            return "all_used"
        d_confirm = self.diff(image, "confirm")
        if d_helper < HELPER_TITLE_MAX and d_confirm < CONFIRM_MAX:
            return "helper_popup"
        d_vis = self.diff(image, "vis_icon")
        if d_scout < SCOUT_MAX and d_vis < VIS_MAX and d_next > 15.0:
            return "scout"
        return "unknown"

    def read_tries(self, image: Image.Image):
        """Number of Persuade tries USED (0..3), or None when it cannot be read."""
        scores = sorted((self.diff(image, f"tries{n}"), n) for n in range(TRIES_COUNT))
        best_score, best = scores[0]
        second_score = scores[1][0]
        if best_score <= TRIES_MAX and second_score - best_score >= TRIES_MARGIN:
            return best
        return None

    def locked_helpers(self, image: Image.Image) -> list[bool]:
        """True for each helper circle that shows the padlock (helper not owned)."""
        result = []
        radius = max(1, round(LOCK_SEARCH_RADIUS * self.scale))
        ref = self.refs["lock"]
        width, height = ref.size
        for base_x, base_y in LOCK_BOXES:
            x0 = round(base_x * self.scale)
            y0 = round(base_y * self.scale)
            best = 255.0
            for dy in range(-radius, radius + 1):
                for dx in range(-radius, radius + 1):
                    crop = image.crop((x0 + dx, y0 + dy, x0 + dx + width, y0 + dy + height))
                    mad = _mad(crop, ref)
                    if mad < best:
                        best = mad
            result.append(best < LOCK_MAX)
        return result

    def row1_selected(self, image: Image.Image) -> bool:
        """True when the first Helper popup row shows the gold selection border."""
        x0, y0, x1, y1 = _crop_box(ROW1_BORDER, self.scale)
        return self._gold_pixels(image.crop((x0, y0, x1, y1))) > ROW1_GOLD_MIN

    def selected_slot(self, image: Image.Image):
        """Roster slot (1..9) with the green selection border, or None."""
        x0, y0, x1, y1 = _crop_box(SLOT_BAND, self.scale)
        band = image.crop((x0, y0, x1, y1))
        red, green, blue = band.split()
        mask = ImageChops.multiply(
            ImageChops.multiply(
                green.point(lambda v: 255 if v > 200 else 0),
                red.point(lambda v: 255 if 80 < v < 170 else 0),
            ),
            blue.point(lambda v: 255 if v < 110 else 0),
        )
        bbox = mask.getbbox()
        if bbox is None:
            return None
        left, _, right, _ = bbox
        center_x = (left + right) / 2.0 / self.scale + SLOT_BAND[0]
        slot = round((center_x - SLOT_FIRST_CENTER) / SLOT_PITCH) + 1
        if 1 <= slot <= 9:
            return slot
        return None

    @staticmethod
    def _gold_pixels(region: Image.Image) -> int:
        red, green, blue = region.split()
        mask = ImageChops.multiply(
            ImageChops.multiply(
                red.point(lambda v: 255 if v > 140 else 0),
                green.point(lambda v: 255 if v > 105 else 0),
            ),
            ImageChops.multiply(
                blue.point(lambda v: 255 if v < 110 else 0),
                ImageChops.difference(red, blue).point(lambda v: 255 if v > 45 else 0),
            ),
        )
        return mask.histogram()[255]
