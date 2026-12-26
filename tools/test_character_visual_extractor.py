import tempfile
import unittest
from pathlib import Path
import sys

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from character_visual_extractor import classify, crop_sprite, image_stats, safe_name, summarize


class CharacterVisualExtractorTests(unittest.TestCase):
    def test_unity_bottom_left_crop_and_transparency(self):
        image = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
        image.putpixel((2, 7), (255, 0, 0, 255))
        cropped, box = crop_sprite(image, (2, 1, 2, 2))
        self.assertEqual(box, (2, 7, 4, 9))
        self.assertEqual(cropped.size, (2, 2))
        self.assertEqual(cropped.getpixel((0, 0)), (255, 0, 0, 255))
        self.assertTrue(image_stats(cropped)["has_transparency"])

    def test_invalid_rectangle_is_rejected(self):
        with self.assertRaises(ValueError):
            crop_sprite(Image.new("RGBA", (4, 4)), (10, 10, 1, 1))

    def test_collision_safe_name_basis(self):
        self.assertEqual(safe_name("SPR/Icon:PC 01"), "SPR_Icon_PC_01")
        self.assertEqual(classify("SPR_Icon_Stance_EagleClaw", {"stances"}), ("stances", "stances"))

    def test_manifest_summary_distinguishes_existing_and_failed(self):
        summary = summarize([
            {"category": "skills", "extraction_status": "extracted"},
            {"category": "skills", "extraction_status": "existing"},
            {"category": "skills", "extraction_status": "failed"},
        ])
        self.assertEqual(summary["available"], 2)
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["by_category"]["skills"]["available"], 2)

    def test_png_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.png"
            image = Image.new("RGBA", (3, 2), (20, 30, 40, 128))
            image.save(path)
            with Image.open(path) as reopened:
                self.assertEqual(reopened.size, (3, 2))
                self.assertEqual(reopened.mode, "RGBA")


if __name__ == "__main__":
    unittest.main()
