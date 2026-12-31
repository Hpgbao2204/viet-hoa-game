"""LÖVE (Lua): Balatro... Dữ liệu là file zip, thường dính sau file .exe."""
import io
import re
import zipfile

from .. import fonts
from ..core import Entry
from . import Engine, FontInfo

TOK = re.compile(
    r"""--\[\[.*?\]\]|--[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\[\[.*?\]\]|[A-Za-z_]\w*|[-\d.]+|[{}\[\]=,;]|\S""", re.S)
LANGDIR = re.compile(r"(^|/)(locali[sz]ation|lang|langs|languages?|locales?|i18n)/([^/]+)\.lua$", re.I)


def unquote(s):
    if s.startswith("[["):
        return s[2:-2]
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m[1], m[1]), s[1:-1], flags=re.S)


def quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def parse(src):
    """[(đường dẫn, [chuỗi], đầu, cuối, là_danh_sách)]. Danh sách toàn chuỗi được gộp làm một câu."""
    toks = [(m[0], m.start(), m.end()) for m in TOK.finditer(src) if not m[0].startswith("--")]
    out = []
    is_str = lambda t: t[:1] in "\"'" or t.startswith("[[")

    def table(i, path):
        items, n, start = [], 0, toks[i][1]
        i += 1
        while toks[i][0] != "}":
            t = toks[i][0]
            if t in ",;":
                i += 1
                continue
            key = None
            if t == "[" and toks[i + 2][0] == "]":
                key = unquote(toks[i + 1][0]) if is_str(toks[i + 1][0]) else toks[i + 1][0]
                i += 4
            elif i + 1 < len(toks) and toks[i + 1][0] == "=" and re.match(r"[A-Za-z_]", t):
                key = t
                i += 2
            pos = key is None
            if pos:
                n += 1
                key = str(n)
            t, a, b = toks[i]
            if t == "{":
                i, sub = table(i, path + [key])
                items.append((False, sub))
            else:
                j = i
                while toks[j][0] not in (",", ";", "}"):
                    j += 1
                if is_str(t) and j == i + 1:
                    items.append((pos, (path + [key], [unquote(t)], a, b, False)))
                else:
                    items.append((False, None))
                i = j
        end = toks[i][2]
        if items and all(pos for pos, _ in items):
            out.append((".".join(path), [x[1][1][0] for x in items], start, end, True))
        else:
            for _, x in items:
                if isinstance(x, tuple):
                    out.append((".".join(x[0]),) + x[1:])
        return i + 1, None

    first = next((i for i, t in enumerate(toks) if t[0] == "{"), None)
    if first is not None:
        table(first, [])
    return sorted(out, key=lambda e: e[2])


def rebuild(src, tr):
    out, last = [], 0
    for path, parts, a, b, is_list in parse(src):
        if path not in tr:
            continue
        new = tr[path]
        out.append(src[last:a])
        out.append("{" + ",".join(quote(x) for x in new.split("\n")) + "}" if is_list else quote(new))
        last = b
    out.append(src[last:])
    return "".join(out)


class Love(Engine):
    id, name = "love", "LÖVE (Lua)"

    @classmethod
    def detect(cls, root):
        for p in sorted(root.glob("*.love")) + sorted(root.glob("*.exe")):
            try:
                with zipfile.ZipFile(p) as z:
                    if "main.lua" in z.namelist():
                        e = cls(root)
                        e.file = p
                        return e
            except (zipfile.BadZipFile, OSError):
                pass

    def _files(self):
        with zipfile.ZipFile(self.file) as z:
            return {LANGDIR.search(n)[3]: (n, z.read(n).decode("utf-8")) for n in z.namelist() if LANGDIR.search(n)}

    def langs(self):
        return {k: len(parse(s)) for k, (_, s) in self._files().items()}

    def extract(self, lang):
        return [Entry(p, "\n".join(v)) for p, v, *_ in parse(self._files()[lang][1])]

    def fonts(self):
        r = []
        with zipfile.ZipFile(self.file) as z:
            for n in z.namelist():
                if n.lower().endswith((".ttf", ".otf")):
                    r.append(FontInfo(n, "ttf", len(fonts.missing(z.read(n))), n.lower().endswith(".ttf")))
        return r

    def build(self, tr, lang, slot, out, fix_fonts, log):
        name, src = self._files()[slot]
        new = {name: rebuild(src, tr).encode("utf-8")}
        raw = self.file.read_bytes()
        z = zipfile.ZipFile(io.BytesIO(raw))
        if fix_fonts:
            for n in z.namelist():
                if n.lower().endswith(".ttf"):
                    data, k = fonts.patch(z.read(n))
                    if k:
                        new[n] = data
                        log(f"Font {n}: thêm {k} chữ")
        start = min(i.header_offset for i in z.infolist())
        buf = io.BytesIO(raw[:start])
        buf.seek(0, 2)
        with zipfile.ZipFile(buf, "a", zipfile.ZIP_DEFLATED) as w:
            for i in z.infolist():
                ni = zipfile.ZipInfo(i.filename, i.date_time)
                ni.compress_type, ni.external_attr = i.compress_type, i.external_attr
                w.writestr(ni, new.get(i.filename) if i.filename in new else z.read(i))
        self.save(out, self.file.relative_to(self.root), buf.getvalue())


ENGINE = Love
