"""Draws the store icon (512x512, opaque): a pale ghost on a dark purple field. Standard library only.

    python3 tools/make_icon.py
"""
import math
import struct
import zlib

N = 512


def ghost_alpha(x: float, y: float) -> float:
    """1 inside the ghost, 0 outside, with a soft 1.5 px edge."""
    cx, top, r = 256.0, 110.0, 120.0
    # head: a circle; body: a rectangle below its centre with a wavy hem
    d_head = math.hypot(x - cx, y - (top + r)) - r
    hem = 400 + 18 * math.sin((x - 136) / 240 * math.pi * 6)
    in_body = (cx - r <= x <= cx + r) and (top + r <= y)
    d_body = max(abs(x - cx) - r, (top + r) - y, y - hem) if in_body or True else 9
    d = min(d_head, d_body)
    return max(0.0, min(1.0, 0.5 - d / 1.5))


def pixel(x: int, y: int) -> tuple[int, int, int]:
    # background: deep purple vignette
    dx, dy = (x - 256) / 256, (y - 230) / 256
    v = min(1.0, math.hypot(dx, dy))
    bg = (int(34 - 22 * v), int(18 - 12 * v), int(40 - 26 * v))
    # ember glow behind the ghost
    glow = max(0.0, 1 - math.hypot(x - 256, y - 270) / 230) ** 2
    bg = (min(255, bg[0] + int(120 * glow)), min(255, bg[1] + int(50 * glow)), min(255, bg[2] + int(10 * glow)))
    a = ghost_alpha(x + 0.5, y + 0.5)
    body = (236, 245, 242)
    # shade the lower part slightly so the sheet has depth
    shade = max(0.0, (y - 250) / 300)
    body = (int(body[0] - 40 * shade), int(body[1] - 25 * shade), int(body[2] - 20 * shade))
    c = tuple(int(bg[i] * (1 - a) + body[i] * a) for i in range(3))
    # eyes and mouth
    for ex in (214, 298):
        if math.hypot(x - ex, y - 250) < 20:
            c = (20, 10, 28)
        if math.hypot(x - ex + 6, y - 244) < 6:
            c = (255, 138, 61)
    if math.hypot(x - 256, y - 318) < 22 and y > 318:
        c = (20, 10, 28)
    return c


def write_png(path: str) -> None:
    raw = bytearray()
    for y in range(N):
        raw.append(0)
        for x in range(N):
            raw.extend(pixel(x, y))

    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack("!I", len(data)) + body + struct.pack("!I", zlib.crc32(body) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack("!IIBBBBB", N, N, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


if __name__ == "__main__":
    write_png("assets/icon.png")
    print("wrote assets/icon.png")
