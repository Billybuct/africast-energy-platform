"""The plots: valid PNG files, identical bytes for identical input, and no crash on missing numbers."""
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from .support import png

DIRECTORY = Path(tempfile.gettempdir()) / 'fengyun_validation_png_tests'


def read_png(path):
    raw = Path(path).read_bytes()
    if raw[:8] != b'\x89PNG\r\n\x1a\n':
        raise AssertionError('not a PNG file')
    width, height = struct.unpack('>2I', raw[16:24])
    position, payload = 8, b''
    while position < len(raw):
        length = struct.unpack('>I', raw[position:position + 4])[0]
        tag = raw[position + 4:position + 8]
        if tag == b'IDAT':
            payload += raw[position + 8:position + 8 + length]
        position += 12 + length
    stride = width * 3 + 1
    pixels = zlib.decompress(payload)
    if len(pixels) != stride * height:
        raise AssertionError('pixel data does not match the header')
    return width, height, [pixels[row * stride + 1:(row + 1) * stride] for row in range(height)]


def colours(rows):
    seen = {}
    for row in rows:
        for index in range(0, len(row), 3):
            colour = row[index:index + 3]
            seen[colour] = seen.get(colour, 0) + 1
    return seen


class PlotTests(unittest.TestCase):
    def setUp(self):
        DIRECTORY.mkdir(parents=True, exist_ok=True)

    def test_line_chart_is_a_valid_png_with_the_requested_size(self):
        path = DIRECTORY / 'line.png'
        png.line_chart(path, [{'label': 'series', 'x': [1, 2, 3], 'y': [1.0, 2.0, 1.5],
                               'color': png.CANDIDATE_COLOR}], 'TITLE', 'X', 'Y', width=320, height=200)
        width, height, rows = read_png(path)
        self.assertEqual((width, height), (320, 200))
        self.assertIn(bytes(png.CANDIDATE_COLOR), colours(rows))

    def test_the_same_input_gives_the_same_bytes(self):
        first, second = DIRECTORY / 'a.png', DIRECTORY / 'b.png'
        series = [{'label': 'one', 'x': [1, 2, 3, 4], 'y': [2.0, 4.0, 1.0, 3.0], 'color': (10, 20, 30)}]
        png.line_chart(first, series, 'TITLE', 'X', 'Y', width=300, height=180)
        png.line_chart(second, series, 'TITLE', 'X', 'Y', width=300, height=180)
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_bar_chart_survives_missing_values(self):
        path = DIRECTORY / 'bars.png'
        png.bar_chart(path, ['a', 'b', 'c'], [1.0, float('nan'), -2.0], [0.5, float('nan'), -3.0],
                      [1.5, float('nan'), -1.0], 'TITLE', 'Y', width=300, height=180)
        width, height, rows = read_png(path)
        self.assertEqual((width, height), (300, 180))
        self.assertGreater(len(colours(rows)), 2)

    def test_a_single_point_still_draws(self):
        path = DIRECTORY / 'point.png'
        png.line_chart(path, [{'label': 'single', 'x': [1], 'y': [5.0], 'color': (0, 0, 0)}], 'TITLE', 'X', 'Y',
                       width=200, height=120)
        width, _, rows = read_png(path)
        self.assertEqual(width, 200)
        self.assertGreater(len(colours(rows)), 1)

    def test_text_width_matches_the_font(self):
        canvas = png.Canvas(200, 60)
        self.assertEqual(canvas.text_width('ABC'), 3 * 6)
        self.assertGreater(canvas.text_width('ABC', 2), canvas.text_width('ABC'))


if __name__ == '__main__':
    unittest.main()
