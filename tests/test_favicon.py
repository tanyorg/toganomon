#!/usr/bin/env python3
"""The favicon: one drawing in console/ and web/ (SVG, and PNG copies for
Safari from tools/make_favicon_png.sh), linked from both pages.
Run: python3 tests/test_favicon.py"""
import os
import struct
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return f.read()


class FaviconTest(unittest.TestCase):
    def test_same_file_in_both_dirs(self):
        self.assertEqual(read("console/favicon.svg"), read("web/favicon.svg"))

    def test_valid_svg_square_viewbox(self):
        root = ET.fromstring(read("console/favicon.svg"))
        self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
        self.assertEqual(root.get("viewBox"), "0 0 32 32")
        # self-contained: no external references, scripts or text (fonts differ per OS)
        svg = read("console/favicon.svg")
        for bad in ("<script", "<text", "href=", "<image"):
            self.assertNotIn(bad, svg)

    def test_png_copies(self):
        for name, size in (("apple-touch-icon.png", 180), ("favicon-32.png", 32)):
            with open(os.path.join(ROOT, "console", name), "rb") as f:
                png = f.read()
            with open(os.path.join(ROOT, "web", name), "rb") as f:
                self.assertEqual(f.read(), png, name)
            self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n", name)
            self.assertEqual(png[12:16], b"IHDR", name)
            self.assertEqual(struct.unpack(">II", png[16:24]), (size, size), name)

    def test_pages_link_them(self):
        for page in ("console/index.html", "web/index.html"):
            html = read(page)
            self.assertRegex(html, r'<link rel="icon" type="image/svg\+xml" href="favicon\.svg">', page)
            self.assertRegex(html, r'<link rel="icon" type="image/png" sizes="32x32" href="favicon-32\.png">', page)
            self.assertRegex(html, r'<link rel="apple-touch-icon" href="apple-touch-icon\.png">', page)


if __name__ == "__main__":
    unittest.main()
