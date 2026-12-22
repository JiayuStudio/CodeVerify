"""Portable image rules at native resolution, with real synthetic pixel samples."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import portable as cv


@unittest.skipUnless(cv.capabilities()["pillow"], "Pillow not installed")
class ImageBounds(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name).resolve() / "sample.png"
        self.img = Image.new("RGBA", (12, 10), (255, 200, 100, 0))
        self.box = [2, 1, 9, 8]

    def check_file(self, bounds, **kwargs):
        self.img.save(self.file, **kwargs)
        return cv.run([str(self.file)], {"alpha_bounds": bounds})["items"][0]

    def test_inclusive_and_transparent_rgb(self):
        self.assertIn("alpha_bounds", cv.capabilities()["condition_fields"]["photo"])
        self.img.putpixel((2, 8), (255, 0, 0, 1))
        self.img.putpixel((9, 1), (0, 0, 0, 255))
        result = self.check_file(self.box)
        self.assertEqual(result["status"], "review")
        self.assertTrue(result["details"]["technical_pass"])
        self.assertTrue(result["details"]["alpha_within_bounds"])
        self.assertEqual(result["details"]["alpha_bbox"], self.box)
        self.assertNotIn("alpha_violation", result["details"])

    def test_four_edges_with_transparent_corners(self):
        self.img.putpixel((2, 1), (128, 128, 128, 90))
        self.img.putpixel((9, 8), (128, 128, 128, 90))
        for x, y in ((1, 4), (10, 6), (5, 0), (7, 9)):
            with self.subTest(x=x, y=y):
                self.img.putpixel((x, y), (0, 0, 0, 1))
                result = self.check_file(self.box)
                self.assertEqual(result["status"], "fail")
                self.assertFalse(result["details"]["technical_pass"])
                self.assertEqual(result["details"]["alpha_violation"], dict(x=x, y=y, alpha=1))
                self.img.putpixel((x, y), (255, 255, 255, 0))

    def test_exif_orientation(self):
        from PIL import Image
        exif = Image.Exif()
        exif[274] = 6
        self.img.putpixel((3, 2), (0, 0, 0, 1))
        result = self.check_file([7, 3, 7, 3], exif=exif)
        self.assertEqual(result["details"]["alpha_bbox"], [7, 3, 7, 3])
        self.assertTrue(result["details"]["technical_pass"])
        self.assertEqual((result["details"]["width"], result["details"]["height"]), (10, 12))

    def test_thumbnail_does_not_erase_native_alpha(self):
        from PIL import Image
        self.img = Image.new("RGBA", (2048, 1024))
        self.img.putpixel((890, 432), (255, 255, 255, 1))
        result = self.check_file([890, 432, 890, 432])
        self.assertTrue(result["details"]["technical_pass"])
        self.assertEqual(result["details"]["alpha_bbox"], [890, 432, 890, 432])

    def test_fully_transparent_requires_review(self):
        result = self.check_file(self.box)
        self.assertEqual(result["status"], "review")
        self.assertIsNone(result["details"]["alpha_within_bounds"])
        self.assertFalse(result["details"]["technical_pass"])
        self.assertIn("transparent", [issue["code"] for issue in result["issues"]])

    def test_invalid_rules_not_image_failure(self):
        for invalid in (None, [1], [1, 2, 1, 1], [-1, 0, 0, 0], [True, 1, 2, 2],
                        [0.0, 1, 2, 3], [0, 0, 12, 9], [0, 0, 11, 10]):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.check_file(invalid)["status"], "unsupported")

    def test_unsupported_api_distinct_from_corruption(self):
        with patch("PIL.ImageOps.exif_transpose", side_effect=TypeError("unsupported operation")):
            self.assertEqual(self.check_file(self.box)["status"], "unsupported")
        self.file.write_bytes(b"truncated PNG")
        self.assertEqual(cv.run([str(self.file)], {"alpha_bounds": self.box})["status"], "fail")


if __name__ == "__main__":
    unittest.main()
