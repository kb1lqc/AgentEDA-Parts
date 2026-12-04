"""Draw red boxes on a review image (stdlib only): the Locate boxes of a row, for viewers that do not draw them.

mark(src, boxes, out) -> bool: reads a PNG written by ds_review.py (4-bit or 8-bit grayscale, filter 0), draws each box
(percent of the page: x0, y0, x1, y1) as a red outline and writes an 8-bit RGB PNG to out. False (nothing written) when
there is no box or the source is not such a PNG. Deterministic: same input, same bytes."""
import struct
import sys
import zlib

RED = b"\xff\x00\x00"
PAD, THICK = 3, 3
_N4 = bytes((v >> 4) * 17 for v in range(256))
_L4 = bytes((v & 15) * 17 for v in range(256))


def _chunks(data):
    p = 8
    while p + 8 <= len(data):
        n, t = struct.unpack(">I4s", data[p:p + 8])
        yield t, data[p + 8:p + 8 + n]
        p += 12 + n


def _gray_rows(data):
    """-> (w, h, [bytearray of w gray bytes]) or None."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    ch = list(_chunks(data))
    hdr = next((d for t, d in ch if t == b"IHDR"), None)
    if not hdr:
        return None
    w, h, depth, ctype, _, _, ilace = struct.unpack(">IIBBBBB", hdr)
    if ctype != 0 or depth not in (4, 8) or ilace:
        return None
    raw = zlib.decompress(b"".join(d for t, d in ch if t == b"IDAT"))
    stride = (w if depth == 8 else (w + 1) // 2) + 1
    if len(raw) != stride * h:
        return None
    rows = []
    for y in range(h):
        line = raw[y * stride:(y + 1) * stride]
        if line[0]:
            return None  # filtered rows: not written by ds_review.py
        body = line[1:]
        if depth == 8:
            rows.append(bytearray(body))
        else:
            g = bytearray(2 * len(body))
            g[0::2], g[1::2] = body.translate(_N4), body.translate(_L4)
            rows.append(g[:w])
    return w, h, rows


def mark(src, boxes, out):
    if not boxes:
        return False
    got = _gray_rows(open(src, "rb").read())
    if not got:
        return False
    w, h, gray = got
    rgb = []
    for g in gray:
        r = bytearray(3 * w)
        r[0::3] = r[1::3] = r[2::3] = g
        rgb.append(r)
    for b in boxes:
        x0, y0, x1, y1 = b
        x0, x1 = max(0, int(w * x0 / 100) - PAD), min(w, int(w * x1 / 100) + PAD + 1)
        y0, y1 = max(0, int(h * y0 / 100) - PAD), min(h, int(h * y1 / 100) + PAD + 1)
        if x1 <= x0 or y1 <= y0:
            continue
        for y in range(y0, y1):
            if y - y0 < THICK or y1 - 1 - y < THICK:
                rgb[y][3 * x0:3 * x1] = RED * (x1 - x0)
            else:
                t = min(THICK, x1 - x0)
                rgb[y][3 * x0:3 * (x0 + t)] = RED * t
                rgb[y][3 * (x1 - t):3 * x1] = RED * t

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(b"".join(b"\x00" + bytes(r) for r in rgb), 9)) + chunk(b"IEND", b""))
    with open(out, "wb") as f:
        f.write(png)
    return True


if __name__ == "__main__":  # mark_boxes.py SRC OUT x0,y0,x1,y1 [x0,y0,x1,y1 ...]
    ok = mark(sys.argv[1], [[float(v) for v in a.split(",")] for a in sys.argv[3:]], sys.argv[2])
    print("boxed" if ok else "not boxed")
    sys.exit(0 if ok else 1)
