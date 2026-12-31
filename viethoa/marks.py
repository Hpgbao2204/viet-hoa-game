"""Ghép chữ tiếng Việt từ chữ có sẵn trong font: chữ gốc + dấu.

Hai kiểu dấu: "pixel" (ô vuông, cho font pixel) và nét mềm (cho font thường).
Toạ độ: gốc ở đường chân chữ, y hướng lên.
"""
import math
import unicodedata

NAMES = {
    "\u0302": "circ", "\u0306": "breve", "\u031b": "horn",
    "\u0301": "acute", "\u0300": "grave", "\u0309": "hook", "\u0303": "tilde", "\u0323": "dot",
}
SHAPES = ("circ", "breve", "horn", "stroke")

PIXEL = {  # hàng trên cùng trước
    "circ": (".X.", "X.X"), "breve": ("X.X", ".X."),
    "acute": (".X", "X."), "grave": ("X.", ".X"),
    "hook": ("XX.", "..X", ".X."), "tilde": (".X.X", "X.X."),
    "dot": ("X",), "horn": (".X", "X."),
}

BOLD = {  # font pixel có nét dày từ 2 ô
    "circ": (".XX.", "XXXX", "X..X"), "breve": ("X..X", "XXXX", ".XX."),
    "acute": (".X", "XX", "X."), "grave": ("X.", "XX", ".X"),
    "hook": ("XXX", "..X", ".X."), "tilde": (".XX.X", "X.XX."),
    "dot": ("XX", "XX"), "horn": (".XX", ".XX", "XX."),
}


def split(c):
    if c in "đĐ":
        return ("d" if c == "đ" else "D"), ["stroke"]
    d = unicodedata.normalize("NFD", c)
    return d[0], [NAMES[m] for m in d[1:]]


def _arc(cx, cy, rx, ry, a0, a1, n=10):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


# nét mềm: đơn vị = chiều cao chữ x, tâm ngang ở 0, đáy ở 0
SMOOTH = {
    "circ": ([(-.24, 0), (0, .2), (.24, 0)], .2),
    "breve": (_arc(0, .19, .23, .19, 180, 360), .19),
    "acute": ([(-.09, 0), (.1, .2)], .2),
    "grave": ([(.09, 0), (-.1, .2)], .2),
    "hook": (_arc(0, .21, .1, .09, 160, -70) + [(0, .08), (0, .02)], .3),
    "tilde": ([(-.25 + .5 * i / 14, .07 - .07 * math.sin(2 * math.pi * i / 14 + math.pi)) for i in range(15)], .14),
    "dot": ([(0, 0), (0, 0)], 0.0),
    "horn": ([(-.06, -.05), (.1, .02), (.13, .2)], .2),
}


class Plan:
    """Kết quả ghép: bắt đầu từ glyph nào, thêm ô pixel / nét nào."""

    def __init__(self, start, strip_dot):
        self.start, self.strip_dot = start, strip_dot
        self.cells = []    # (x, y, w, h) hình chữ nhật
        self.strokes = []  # (các điểm, bán kính)
        self.grow = 0

    def extent(self):
        b = [(x, y, x + w, y + h) for x, y, w, h in self.cells]
        for pts, r in self.strokes:
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            b.append((min(xs) - r, min(ys) - r, max(xs) + r, max(ys) + r))
        return (min(v[0] for v in b), min(v[1] for v in b), max(v[2] for v in b), max(v[3] for v in b)) if b else None


def plan(c, has, bbox, unit=None, stem=None):
    """unit: cạnh một ô pixel (None = font thường, khi đó stem là độ dày nét)."""
    base, marks = split(c)
    shapes = [m for m in marks if m in SHAPES]
    tones = [m for m in marks if m not in SHAPES]
    start = base
    if not has(base):
        return None
    comb = {v: k for k, v in NAMES.items()}
    if shapes and shapes != ["stroke"]:
        pre = unicodedata.normalize("NFC", base + "".join(comb[m] for m in shapes))
        if len(pre) == 1 and has(pre):
            start, shapes = pre, []
    above = [m for m in shapes if m in ("circ", "breve")] + [m for m in tones if m != "dot"]
    strip = False
    if base in "ij" and above:
        if has("ı") and base == "i":
            start = "ı"
        else:
            strip = True
    p = Plan(start, strip)
    bx0, by0, bx1, by1 = bbox(base)
    top = bbox(start)[3]
    xh = bbox("x")[3] if has("x") else bbox("X")[3] * .7
    if strip:
        top = by1 = xh
    cx = (bx0 + bx1) / 2

    if unit:
        u = unit
        pat = BOLD if stem and stem >= 2 * u else PIXEL
        def put(name, x, y):
            rows = pat[name]
            for r, row in enumerate(rows):
                for q, ch in enumerate(row):
                    if ch == "X":
                        p.cells.append((x + q * u, y + (len(rows) - 1 - r) * u, u, u))
        snap = lambda v: math.floor(v / u + .5) * u
        def above_put(name, y):
            w = len(pat[name][0])
            put(name, snap(cx - w * u / 2), y)
            return y + len(pat[name]) * u
        for m in shapes:
            if m == "horn":
                put("horn", bx1 - (u if pat is BOLD else 0), by1 - u)
                p.grow = 2 * u
            elif m == "stroke":
                y = snap(by1 * .78) if base == "d" else snap(by1 * .5)
                x0, x1 = (bx1 - 3 * u, bx1 + u) if base == "d" else (bx0 - u, bx0 + 3 * u)
                p.cells.append((x0, y, x1 - x0, u))
                p.grow = u if base == "d" else 0
        stacked = 0
        for m in above:
            # dấu chồng lên dấu thì bỏ khe hở cho đỡ cao
            hat = stacked or start not in (base, "ı")
            if hat and "circ" in split(c)[1] and m in ("acute", "grave", "hook"):
                # ấ ầ ẩ: đặt dấu bên phải mũ, chỉ nhô lên một chút
                put(m, snap(cx + len(pat["circ"][0]) * u / 2), top - (len(pat[m]) - 2) * u)
            else:
                top = above_put(m, top + (0 if hat else u))
            stacked += 1
        if "dot" in tones:
            d = pat["dot"]
            put("dot", snap(cx - len(d[0]) * u / 2), by0 - (len(d) + 1) * u)
        return p

    r = max(stem * .3, xh * .035)
    gap = xh * .1 + r
    def draw(name, x, y, k=1.0):
        pts, h = SMOOTH[name]
        p.strokes.append(([(x + a * xh * k, y + b * xh * k) for a, b in pts], r))
        return y + h * xh * k + r
    for m in shapes:
        if m == "horn":
            draw("horn", bx1, by1 - r)
            p.grow = xh * .1
        elif m == "stroke":
            y = by1 * .8 if base == "d" else by1 * .5
            w = (bx1 - bx0) * .55
            a = (bx1 - w * .8, bx1 + w * .25) if base == "d" else (bx0 - w * .1, bx0 + w * .72)
            p.strokes.append(([(a[0], y), (a[1], y)], r * .9))
            p.grow = w * .15 if base == "d" else 0
    for i, m in enumerate(above):
        first = i == 0 and start == base or i == 0 and strip
        top = draw(m, cx, top + (gap if first else xh * .04 + r), 1 if first else .85)
    if "dot" in tones:
        rr = max(stem * .6, xh * .07)
        p.strokes.append(([(cx, by0 - xh * .12 - rr)] * 2, rr))
    return p


def distance(x, y, pts, r):
    """Khoảng cách có dấu tới nét (dương = bên trong)."""
    best = 1e9
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        dx, dy = x1 - x0, y1 - y0
        L = dx * dx + dy * dy
        t = 0 if not L else max(0, min(1, ((x - x0) * dx + (y - y0) * dy) / L))
        best = min(best, math.hypot(x - x0 - t * dx, y - y0 - t * dy))
    return r - best


def polygons(pts, r):
    """Biến nét thành các đa giác lồi (cùng chiều kim đồng hồ) để vẽ vào outline."""
    out = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        a = math.degrees(math.atan2(y1 - y0, x1 - x0))
        if (x0, y0) == (x1, y1):
            out.append(_arc(x0, y0, r, r, 360, 0, 16)[:-1])
        else:
            out.append(_arc(x1, y1, r, r, a + 90, a - 90, 5) + _arc(x0, y0, r, r, a - 90, a - 270, 5))
    return out
