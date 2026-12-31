"""Game để chữ dạng file: JSON/CSV/PO/key=value trong thư mục ngôn ngữ, kể cả trong .jar/.zip."""
import csv
import io
import json
import re
import zipfile

from .. import fonts
from ..core import Entry
from . import ENGLISH, Engine, FontInfo

CODE = re.compile(r"^(?:[a-z]{2,3}(?:[-_][A-Za-z0-9]{2,4})?|english|vietnamese|french|german|spanish|russian|polish|"
                  r"japanese|korean|italian|portuguese|turkish|chinese|schinese|tchinese)$", re.I)
LANGDIR = re.compile(r"(locali[sz]ation|langs?|languages?|locales?|i18n|translations?)$", re.I)
NAMED = {"english": "en", "vietnamese": "vi", "french": "fr", "german": "de", "spanish": "es", "russian": "ru", "polish": "pl",
         "japanese": "ja", "korean": "ko", "italian": "it", "portuguese": "pt", "turkish": "tr", "chinese": "zh"}


def csv_langs(header):
    """{mã: cột} nếu hàng đầu là danh sách ngôn ngữ."""
    r = {}
    for i, h in enumerate(header):
        k = h.strip().strip('"')
        m = re.search(r"\(([a-zA-Z]{2}(?:-[A-Za-z]+)?)\)$", k)
        k = m[1] if m else k
        if CODE.match(k) and k.lower() not in ("id", "key", "tag", "name", "type"):
            r[NAMED.get(k.lower(), k)] = i
    return r if any(k.lower() in ENGLISH for k in r) else {}


def json_get(x, path=""):
    if isinstance(x, str):
        return [(path, x)] if x else []
    it = x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ()
    return [e for k, v in it for e in json_get(v, f"{path}\x1f{k}" if path else str(k))]


def json_set(x, tr):
    for path, v in tr.items():
        cur, keys = x, path.split("\x1f")
        for k in keys[:-1]:
            cur = cur[int(k)] if isinstance(cur, list) else cur[k]
        k = keys[-1]
        cur[int(k) if isinstance(cur, list) else k] = v


KV = re.compile(r"^(\s*[^#;=\[\s][^=]*?\s*=\s*)(.*)$")


def get(name, raw):
    """[(khoá, chữ)] của một file."""
    s = raw.decode("utf-8-sig")
    ext = name.rsplit(".", 1)[-1].lower()
    if ext == "json":
        return json_get(json.loads(s))
    return [(str(i), m[2]) for i, l in enumerate(s.splitlines()) if (m := KV.match(l)) and m[2]]


def put(name, raw, tr):
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    s = raw.decode("utf-8-sig")
    if name.lower().endswith(".json"):
        x = json.loads(s)
        json_set(x, tr)
        return bom + json.dumps(x, ensure_ascii=False, indent=2).encode("utf-8")
    nl = "\r\n" if "\r\n" in s else "\n"
    lines = s.splitlines()
    for i, v in tr.items():
        lines[int(i)] = KV.match(lines[int(i)])[1] + v.replace("\n", "\\n")
    return bom + (nl.join(lines) + nl).encode("utf-8")


class Text(Engine):
    id, name = "text", "File chữ rời"
    EXT = (".json", ".ini", ".properties", ".lang", ".txt")

    @classmethod
    def detect(cls, root):
        for a in sorted(root.glob("*.jar"), key=lambda p: -p.stat().st_size)[:2]:
            e = cls(root)
            e.zip = a
            if e._find():
                e.name = f"Java ({a.name})"
                return e
        e = cls(root)
        e.zip = None
        return e if e._find() else None

    def _names(self):
        if self.zip:
            with zipfile.ZipFile(self.zip) as z:
                return z.namelist()
        return [p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file()]

    def _read(self, name):
        if self.zip:
            with zipfile.ZipFile(self.zip) as z:
                return z.read(name)
        return (self.root / name).read_bytes()

    def _find(self):
        """{mã: [file]} theo kiểu lang/en/*.json hoặc lang/en.json"""
        if hasattr(self, "_map"):
            return self._map
        r = {}
        for n in self._names():
            if not n.lower().endswith(self.EXT) or "node_modules" in n:
                continue
            p = n.split("/")
            for i in range(len(p) - 1):
                if LANGDIR.search(p[i]):
                    code = p[i + 1] if i + 2 < len(p) else p[i + 1].rsplit(".", 1)[0]
                    if CODE.match(code):
                        r.setdefault(code, []).append(n)
                    break
        self._map = r if any(k.lower() in ENGLISH for k in r) else {}
        return self._map

    def _items(self, name):
        try:
            return get(name, self._read(name))
        except ValueError:
            return []

    def langs(self):
        return {k: sum(len(self._items(n)) for n in v) for k, v in self._find().items()}

    def _tail(self, code, n):
        """Phần tên file không phụ thuộc ngôn ngữ, để ghép en <-> vi."""
        return "/".join(x if x.rsplit(".", 1)[0] != code else "@" for x in n.split("/"))

    def extract(self, lang):
        return [Entry(f"{self._tail(lang, n)}|{k}", v) for n in self._find()[lang] for k, v in self._items(n)]

    def fonts(self):
        r = []
        for n in self._names():
            if n.lower().endswith((".ttf", ".otf")):
                try:
                    r.append(FontInfo(n, "ttf", len(fonts.missing(self._read(n))), n.lower().endswith(".ttf")))
                except Exception:
                    pass
        return r

    def build(self, tr, lang, slot, out, fix_fonts, log):
        new = {}
        for n in self._find()[slot]:
            pre = self._tail(slot, n) + "|"
            mine = {k[len(pre):]: v for k, v in tr.items() if k.startswith(pre)}
            if mine:
                new[n] = put(n, self._read(n), mine)
        if fix_fonts:
            for f in self.fonts():
                if f.missing and f.can_fix:
                    data, k = fonts.patch(self._read(f.name))
                    if k:
                        new[f.name] = data
                        log(f"Font {f.name}: thêm {k} chữ")
        if not self.zip:
            for n, d in new.items():
                self.save(out, n, d)
            return
        buf = io.BytesIO()
        with zipfile.ZipFile(self.zip) as z, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as w:
            for i in z.infolist():
                ni = zipfile.ZipInfo(i.filename, i.date_time)
                ni.compress_type, ni.external_attr = i.compress_type, i.external_attr
                w.writestr(ni, new[i.filename] if i.filename in new else z.read(i))
        self.save(out, self.zip.name, buf.getvalue())


ENGINE = Text
