"""Kiểm tra và vá font TTF thiếu chữ tiếng Việt."""
import io
import math

from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

from . import marks
from .core import VI


def missing_in(chars):
    return [c for c in VI if ord(c) not in chars]


def open_font(data):
    return TTFont(io.BytesIO(data), fontNumber=0)


def missing(data):
    return missing_in(open_font(data).getBestCmap() or {})


def _contours(font, name):
    pen = DecomposingRecordingPen(font.getGlyphSet())
    font.getGlyphSet()[name].draw(pen)
    out, cur = [], []
    for op in pen.value:
        cur.append(op)
        if op[0] in ("closePath", "endPath"):
            out.append(cur)
            cur = []
    return out


def _points(contour):
    return [p for _, args in contour for p in args if p]


def _box(contours):
    pts = [p for c in contours for p in _points(c)]
    if not pts:
        return 0, 0, 0, 0
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _pixel_unit(font, cmap):
    """Trả về cạnh ô pixel nếu font chỉ gồm nét ngang dọc trên lưới, ngược lại None."""
    g = 0
    for ch in "aeosxAEMRS":
        if ord(ch) not in cmap:
            continue
        for c in _contours(font, cmap[ord(ch)]):
            if any(op in ("qCurveTo", "curveTo") for op, _ in c):
                return None
            pts = _points(c)
            for a, b in zip(pts, pts[1:] + pts[:1]):
                if a[0] != b[0] and a[1] != b[1]:
                    return None
                g = math.gcd(g, abs(a[0] - b[0]) + abs(a[1] - b[1]))
    return g if g >= font["head"].unitsPerEm / 64 else None


def patch(data, only=None):
    """Thêm chữ tiếng Việt còn thiếu. Trả về (dữ liệu mới, số chữ đã thêm)."""
    font = open_font(data)
    cmap = font.getBestCmap() or {}
    need = [c for c in missing_in(cmap) if not only or c in only]
    if not need or "glyf" not in font:
        return data, 0
    has = lambda ch: ord(ch) in cmap
    cache = {}
    def shape(ch):
        if ch not in cache:
            cache[ch] = _contours(font, cmap[ord(ch)])
        return cache[ch]
    unit = _pixel_unit(font, cmap)
    if unit:
        ch = next((k for k in "lIi1" if has(k)), None)
        b = _box(shape(ch)) if ch else (0, 0, unit, 0)
        stem = b[2] - b[0] if ch == "l" and b[2] - b[0] <= 3 * unit else unit
    else:
        b = _box(shape(".")) if has(".") else (0, 0, font["head"].unitsPerEm / 10, 0)
        stem = b[2] - b[0]
    added = {}
    for c in need:
        p = marks.plan(c, has, lambda ch: _box(shape(ch)), unit, stem)
        if not p:
            continue
        pen = TTGlyphPen(None)
        body = shape(p.start)
        if p.strip_dot:
            limit = max(_box([k])[3] - _box([k])[1] for k in body)
            low = [k for k in body if _box([k])[3] - _box([k])[1] == limit]
            body = low or body
        for contour in body:
            for op, args in contour:
                getattr(pen, op)(*args)
        for x, y, w, h in p.cells:
            _poly(pen, [(x, y), (x, y + h), (x + w, y + h), (x + w, y)])
        for pts, r in p.strokes:
            for poly in marks.polygons(pts, r):
                _poly(pen, poly)
        adv = font["hmtx"][cmap[ord(p.start)]][0]
        added[c] = (pen.glyph(), round(adv + p.grow))
    order = font.getGlyphOrder()
    glyf, hmtx = font["glyf"], font["hmtx"]
    names = {}
    for c, (glyph, adv) in added.items():
        name = f"vi{ord(c):04X}"
        while name in order:
            name += "_"
        names[ord(c)] = name
        glyf[name] = glyph           # tự thêm vào thứ tự glyph
        glyph.recalcBounds(glyf)
        hmtx[name] = (adv, glyph.xMin)
    for t in font["cmap"].tables:
        if t.isUnicode() and t.format != 14:
            t.cmap.update(names)
    for t in ("hdmx", "LTSH", "VDMX", "DSIG"):
        if t in font:
            del font[t]
    out = io.BytesIO()
    font.save(out)
    return out.getvalue(), len(added)


def _poly(pen, pts):
    pen.moveTo((round(pts[0][0]), round(pts[0][1])))
    for x, y in pts[1:]:
        pen.lineTo((round(x), round(y)))
    pen.closePath()
