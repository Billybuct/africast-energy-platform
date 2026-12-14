"""A small, dependency-free PNG writer with a five by seven bitmap font.

Matplotlib is not installed in the shared Python environment and installing it would change an
environment that other results depend on, so the plots of this tool are drawn here directly:
numpy for the pixels, ``zlib`` and ``struct`` from the standard library for the file. The output
is byte-identical for identical input on the same machine, which keeps runs reproducible.
"""
import struct
import zlib
from pathlib import Path

import numpy as np

FONT = {
    ' ': ('00000', '00000', '00000', '00000', '00000', '00000', '00000'),
    '.': ('00000', '00000', '00000', '00000', '00000', '00110', '00110'),
    ',': ('00000', '00000', '00000', '00000', '00110', '00110', '01100'),
    ':': ('00000', '00110', '00110', '00000', '00110', '00110', '00000'),
    ';': ('00000', '00110', '00110', '00000', '00110', '00110', '01100'),
    '-': ('00000', '00000', '00000', '11111', '00000', '00000', '00000'),
    '+': ('00000', '00100', '00100', '11111', '00100', '00100', '00000'),
    '/': ('00001', '00010', '00010', '00100', '01000', '01000', '10000'),
    '%': ('11001', '11010', '00010', '00100', '01000', '01011', '10011'),
    '(': ('00010', '00100', '01000', '01000', '01000', '00100', '00010'),
    ')': ('01000', '00100', '00010', '00010', '00010', '00100', '01000'),
    '[': ('01110', '01000', '01000', '01000', '01000', '01000', '01110'),
    ']': ('01110', '00010', '00010', '00010', '00010', '00010', '01110'),
    '=': ('00000', '00000', '11111', '00000', '11111', '00000', '00000'),
    '<': ('00010', '00100', '01000', '10000', '01000', '00100', '00010'),
    '>': ('01000', '00100', '00010', '00001', '00010', '00100', '01000'),
    '_': ('00000', '00000', '00000', '00000', '00000', '00000', '11111'),
    '*': ('00000', '10101', '01110', '11111', '01110', '10101', '00000'),
    '#': ('01010', '01010', '11111', '01010', '11111', '01010', '01010'),
    "'": ('00100', '00100', '00000', '00000', '00000', '00000', '00000'),
    '?': ('01110', '10001', '00001', '00010', '00100', '00000', '00100'),
    '!': ('00100', '00100', '00100', '00100', '00100', '00000', '00100'),
    '0': ('01110', '10001', '10011', '10101', '11001', '10001', '01110'),
    '1': ('00100', '01100', '00100', '00100', '00100', '00100', '01110'),
    '2': ('01110', '10001', '00001', '00010', '00100', '01000', '11111'),
    '3': ('11111', '00010', '00100', '00010', '00001', '10001', '01110'),
    '4': ('00010', '00110', '01010', '10010', '11111', '00010', '00010'),
    '5': ('11111', '10000', '11110', '00001', '00001', '10001', '01110'),
    '6': ('00110', '01000', '10000', '11110', '10001', '10001', '01110'),
    '7': ('11111', '00001', '00010', '00100', '01000', '01000', '01000'),
    '8': ('01110', '10001', '10001', '01110', '10001', '10001', '01110'),
    '9': ('01110', '10001', '10001', '01111', '00001', '00010', '01100'),
    'A': ('01110', '10001', '10001', '11111', '10001', '10001', '10001'),
    'B': ('11110', '10001', '10001', '11110', '10001', '10001', '11110'),
    'C': ('01110', '10001', '10000', '10000', '10000', '10001', '01110'),
    'D': ('11110', '10001', '10001', '10001', '10001', '10001', '11110'),
    'E': ('11111', '10000', '10000', '11110', '10000', '10000', '11111'),
    'F': ('11111', '10000', '10000', '11110', '10000', '10000', '10000'),
    'G': ('01110', '10001', '10000', '10111', '10001', '10001', '01111'),
    'H': ('10001', '10001', '10001', '11111', '10001', '10001', '10001'),
    'I': ('11111', '00100', '00100', '00100', '00100', '00100', '11111'),
    'J': ('00111', '00010', '00010', '00010', '00010', '10010', '01100'),
    'K': ('10001', '10010', '10100', '11000', '10100', '10010', '10001'),
    'L': ('10000', '10000', '10000', '10000', '10000', '10000', '11111'),
    'M': ('10001', '11011', '10101', '10101', '10001', '10001', '10001'),
    'N': ('10001', '11001', '10101', '10011', '10001', '10001', '10001'),
    'O': ('01110', '10001', '10001', '10001', '10001', '10001', '01110'),
    'P': ('11110', '10001', '10001', '11110', '10000', '10000', '10000'),
    'Q': ('01110', '10001', '10001', '10001', '10101', '10010', '01101'),
    'R': ('11110', '10001', '10001', '11110', '10100', '10010', '10001'),
    'S': ('01111', '10000', '10000', '01110', '00001', '00001', '11110'),
    'T': ('11111', '00100', '00100', '00100', '00100', '00100', '00100'),
    'U': ('10001', '10001', '10001', '10001', '10001', '10001', '01110'),
    'V': ('10001', '10001', '10001', '10001', '10001', '01010', '00100'),
    'W': ('10001', '10001', '10001', '10101', '10101', '11011', '10001'),
    'X': ('10001', '10001', '01010', '00100', '01010', '10001', '10001'),
    'Y': ('10001', '10001', '01010', '00100', '00100', '00100', '00100'),
    'Z': ('11111', '00001', '00010', '00100', '01000', '10000', '11111'),
}

WHITE = (255, 255, 255)
BLACK = (20, 20, 20)
GREY = (170, 170, 170)
CANDIDATE_COLOR = (200, 30, 30)
BASELINE_COLORS = {'nwp_corrected': (30, 60, 190), 'nwp_raw': (30, 140, 90), 'smart_persistence': (120, 60, 170)}


class Canvas:
    """A tiny RGB canvas; coordinates start at the top left pixel."""

    def __init__(self, width, height, background=WHITE):
        self.width, self.height = int(width), int(height)
        self.pixels = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        self.pixels[:, :] = background

    def _clip(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height

    def dot(self, x, y, color):
        if self._clip(x, y):
            self.pixels[y, x] = color

    def line(self, x0, y0, x1, y1, color=BLACK, thickness=1):
        x0, y0, x1, y1 = int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        error = dx + dy
        low = -(thickness // 2)
        high = thickness // 2 + 1
        while True:
            for ox in range(low, high):
                for oy in range(low, high):
                    self.dot(x0 + ox, y0 + oy, color)
            if x0 == x1 and y0 == y1:
                break
            step = 2 * error
            if step >= dy:
                error += dy
                x0 += sx
            if step <= dx:
                error += dx
                y0 += sy

    def rect(self, x0, y0, x1, y1, color=BLACK, fill=False):
        if fill:
            xa, xb = sorted((int(x0), int(x1)))
            ya, yb = sorted((int(y0), int(y1)))
            xa, xb = max(xa, 0), min(xb, self.width - 1)
            ya, yb = max(ya, 0), min(yb, self.height - 1)
            if xa <= xb and ya <= yb:
                self.pixels[ya:yb + 1, xa:xb + 1] = color
            return
        self.line(x0, y0, x1, y0, color)
        self.line(x1, y0, x1, y1, color)
        self.line(x1, y1, x0, y1, color)
        self.line(x0, y1, x0, y0, color)

    def text(self, x, y, message, color=BLACK, scale=1):
        cursor = int(x)
        for character in str(message).upper():
            glyph = FONT.get(character, FONT['?'])
            for row, bits in enumerate(glyph):
                for column, bit in enumerate(bits):
                    if bit == '1':
                        for ox in range(scale):
                            for oy in range(scale):
                                self.dot(cursor + column * scale + ox, int(y) + row * scale + oy, color)
            cursor += 6 * scale
        return cursor

    def text_width(self, message, scale=1):
        return len(str(message)) * 6 * scale

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        height, width = self.pixels.shape[0], self.pixels.shape[1]
        raw = b''.join(b'\x00' + self.pixels[y].tobytes() for y in range(height))
        header = struct.pack('>2I5B', width, height, 8, 2, 0, 0, 0)
        payload = b'\x89PNG\r\n\x1a\n' + _chunk(b'IHDR', header) + _chunk(b'IDAT', zlib.compress(raw, 9)) + _chunk(b'IEND', b'')
        path.write_bytes(payload)
        return path


def _chunk(tag, data):
    body = tag + data
    return struct.pack('>I', len(data)) + body + struct.pack('>I', zlib.crc32(body) & 0xFFFFFFFF)


def _nice_bounds(values, pad=0.08):
    values = [float(v) for v in values if np.isfinite(v)]
    if not values:
        return 0.0, 1.0
    low, high = min(values), max(values)
    if low == high:
        low, high = low - 1.0, high + 1.0
    span = high - low
    return low - pad * span, high + pad * span


def line_chart(path, series, title, x_label, y_label, width=980, height=560, y_bounds=None, horizontal_zero=False):
    """Draw one line per series. ``series`` items are ``{label, x, y, color}``."""
    canvas = Canvas(width, height)
    left, right, top, bottom = 82, width - 232, 52, height - 74
    all_y = [value for item in series for value in item['y']]
    all_x = [value for item in series for value in item['x']]
    y_low, y_high = y_bounds if y_bounds else _nice_bounds(all_y)
    x_low, x_high = (min(all_x), max(all_x)) if all_x else (0, 1)
    if x_low == x_high:
        x_low, x_high = x_low - 1, x_high + 1

    def to_px(xv, yv):
        px = left + (xv - x_low) / (x_high - x_low) * (right - left)
        py = bottom - (yv - y_low) / (y_high - y_low) * (bottom - top)
        return px, py

    canvas.text(left, 16, title, BLACK, 2)
    for step in range(6):
        value = y_low + (y_high - y_low) * step / 5
        _, py = to_px(x_low, value)
        canvas.line(left, py, right, py, GREY)
        label = f'{value:.4g}'
        canvas.text(left - 12 - canvas.text_width(label, 1), py - 3, label)
    ticks = _ticks(x_low, x_high)
    for value in ticks:
        px, _ = to_px(value, y_low)
        canvas.line(px, bottom, px, bottom + 5, BLACK)
        label = f'{value:.4g}'
        canvas.text(px - canvas.text_width(label) / 2, bottom + 10, label)
    if horizontal_zero and y_low < 0 < y_high:
        _, py = to_px(x_low, 0.0)
        canvas.line(left, py, right, py, BLACK, 2)
    canvas.rect(left, top, right, bottom, BLACK)
    for item in series:
        points = [to_px(xv, yv) for xv, yv in zip(item['x'], item['y']) if np.isfinite(yv)]
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            canvas.line(x0, y0, x1, y1, item.get('color', BLACK), 2)
        for x0, y0 in points:
            canvas.rect(x0 - 2, y0 - 2, x0 + 2, y0 + 2, item.get('color', BLACK), fill=True)
    canvas.text((left + right) // 2 - canvas.text_width(x_label) / 2, height - 32, x_label)
    canvas.text(12, top - 26, y_label[0:22])
    legend_y = top + 8
    for item in series:
        color = item.get('color', BLACK)
        canvas.line(right + 18, legend_y + 4, right + 52, legend_y + 4, color, 3)
        canvas.text(right + 60, legend_y, item['label'][0:24])
        legend_y += 20
    return canvas.save(path)


def bar_chart(path, labels, values, lows, highs, title, y_label, width=980, height=560):
    """Draw one bar per label with an error bar from ``lows`` to ``highs``."""
    canvas = Canvas(width, height)
    left, right, top, bottom = 82, width - 44, 52, height - 74
    span = [v for v in list(values) + list(lows) + list(highs) if np.isfinite(v)]
    y_low, y_high = _nice_bounds(span + [0.0], pad=0.12)

    def to_px(yv):
        return bottom - (yv - y_low) / (y_high - y_low) * (bottom - top)

    canvas.text(left, 16, title, BLACK, 2)
    for step in range(6):
        value = y_low + (y_high - y_low) * step / 5
        py = to_px(value)
        canvas.line(left, py, right, py, GREY)
        label = f'{value:.4g}'
        canvas.text(left - 12 - canvas.text_width(label), py - 3, label)
    if y_low < 0 < y_high:
        canvas.line(left, to_px(0.0), right, to_px(0.0), BLACK, 2)
    canvas.rect(left, top, right, bottom, BLACK)
    slot = (right - left) / max(len(labels), 1)
    for index, (label, value, low, high) in enumerate(zip(labels, values, lows, highs)):
        centre = left + slot * (index + 0.5)
        bar = slot * 0.44
        if not np.isfinite(value):
            canvas.text(centre - canvas.text_width('NA') / 2, to_px(0.0) - 18, 'NA')
            canvas.text(centre - canvas.text_width(label[0:18]) / 2, bottom + 10, label[0:18])
            continue
        color = CANDIDATE_COLOR if value > 0 else (30, 60, 190)
        top_y, zero_y = to_px(max(value, 0.0)), to_px(min(value, 0.0))
        canvas.rect(centre - bar / 2, top_y, centre + bar / 2, zero_y, color, fill=True)
        if np.isfinite(low) and np.isfinite(high):
            canvas.line(centre, to_px(low), centre, to_px(high), BLACK)
            canvas.line(centre - 5, to_px(low), centre + 5, to_px(low), BLACK)
            canvas.line(centre - 5, to_px(high), centre + 5, to_px(high), BLACK)
        canvas.text(centre - canvas.text_width(label[0:18]) / 2, bottom + 10, label[0:18])
    canvas.text(12, top - 26, y_label[0:22])
    return canvas.save(path)


def _ticks(low, high):
    span = high - low
    if span <= 0:
        return [low]
    raw = span / 9.0
    magnitude = 10 ** np.floor(np.log10(raw))
    for candidate in (1, 2, 2.5, 5, 10):
        step = candidate * magnitude
        if span / step <= 10:
            break
    first = np.ceil(low / step) * step
    values = []
    value = first
    while value <= high + step * 1e-9:
        values.append(round(float(value), 10))
        value += step
    return values
