import tempfile
import unittest
from pathlib import Path

from PIL import Image

from process import check_url, encode, rendition_width


class ProcessTests(unittest.TestCase):
    def test_wide_original_keeps_proportions(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "original.jpg"
            output = source.with_suffix(".webp")
            Image.new("RGB", (1920, 1080), "#217b56").save(source)
            result = encode(source, output)
            self.assertEqual((result["width"], result["height"]), (1778, 1000))

    def test_small_original_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "original.jpg"
            Image.new("RGB", (1600, 999)).save(source)
            with self.assertRaises(ValueError):
                encode(source, source.with_suffix(".webp"))

    def test_rendition_width(self):
        self.assertEqual(rendition_width(5000, 5000), 1280)
        self.assertEqual(rendition_width(6000, 3375), 1920)

    def test_media_hosts(self):
        check_url("https://upload.wikimedia.org/wikipedia/commons/a/a0/Photo.jpg")
        for url in (
            "https://example.com/photo.jpg",
            "https://thumb.wikimedia.org.example.com/photo.jpg",
        ):
            with self.assertRaises(ValueError):
                check_url(url)

    def test_metadata_filters_irrelevant_observations_and_objects(self):
        from process import eligible

        photo = {"title": "File:Mountain.jpg", "width": 1500, "height": 1000,
                 "author": "Contributor", "revision": "abc"}
        self.assertTrue(eligible(photo))
        self.assertFalse(eligible(dict(photo, title="File:Contenedor solidario.jpg")))
        self.assertFalse(eligible(dict(photo, description="https://www.inaturalist.org/observations/73460064")))
