"""Pravi ikonice aplikacije (icon-180.png, icon-512.png) bez dodatnih biblioteka: samo zlib i struct.

Pokretanje:  python3 web/make_icons.py
Izgled: tamna pozadina preko celog kvadrata (iOS ne poštuje providnost), zeleni zaobljeni kvadrat
i u njemu šahovska tabla 2x2 sa dva bela polja.
"""
import struct
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
BG = (0x26, 0x25, 0x22)
GREEN = (0x81, 0xb6, 0x4c)
DARK = (0x5d, 0x8a, 0x33)      # tamnija zelena za "crna" polja table
WHITE = (0xff, 0xff, 0xff)


def cover(x, y, x0, y0, x1, y1, r):
    """Koliko je piksel (x, y) pokriven zaobljenim pravougaonikom (0..1), sa mekom ivicom od jednog piksela."""
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    qx = abs(x + 0.5 - cx) - ((x1 - x0) / 2 - r)
    qy = abs(y + 0.5 - cy) - ((y1 - y0) / 2 - r)
    d = (max(qx, 0) ** 2 + max(qy, 0) ** 2) ** 0.5 + min(max(qx, qy), 0) - r
    return min(1.0, max(0.0, 0.5 - d))


def render(n):
    # oblici: (x0, y0, x1, y1, poluprečnik ugla, boja), redom kojim se crtaju
    a, b = n * 0.13, n * 0.87                  # zeleni kvadrat
    pad, gap = n * 0.085, n * 0.03             # razmak table od ivice i razmak između polja
    c0, c1 = a + pad, b - pad
    mid = (c0 + c1) / 2
    rc = n * 0.035
    shapes = [(a, a, b, b, n * 0.16, GREEN),
              (c0, c0, mid - gap / 2, mid - gap / 2, rc, WHITE),
              (mid + gap / 2, c0, c1, mid - gap / 2, rc, DARK),
              (c0, mid + gap / 2, mid - gap / 2, c1, rc, DARK),
              (mid + gap / 2, mid + gap / 2, c1, c1, rc, WHITE)]
    rows = bytearray()
    for y in range(n):
        rows.append(0)                         # filter 0 za svaki red
        for x in range(n):
            col = BG
            for x0, y0, x1, y1, r, c in shapes:
                if x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1:
                    k = cover(x, y, x0, y0, x1, y1, r)
                    if k:
                        col = tuple(col[i] + (c[i] - col[i]) * k for i in range(3))
            rows += bytes(int(round(v)) for v in col)
    return bytes(rows)


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)


def write_png(path, n):
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(render(n), 9)) + chunk(b"IEND", b""))
    path.write_bytes(png)
    print(f"{path.name}: {n}x{n}, {len(png)} bajtova")


if __name__ == "__main__":
    for size in (180, 512):
        write_png(HERE / f"icon-{size}.png", size)
