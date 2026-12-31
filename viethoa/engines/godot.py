"""Godot 3/4: file .pck (rời hoặc dính sau .exe), chữ nằm trong *.translation."""
import hashlib
import struct

from .. import fonts
from ..core import Entry
from . import Engine, FontInfo, Locked, ToolError
from ._smaz import decompress

MAGIC = b"GDPC"


class Pck:
    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            self.start = self._find(f)
            if self.start is None:
                raise ToolError("không phải pck")
            f.seek(self.start + 4)
            self.ver, self.major, self.minor, _ = struct.unpack("<4I", f.read(16))
            self.base, self.flags = 0, 0
            if self.ver >= 2:
                self.flags, self.base = struct.unpack("<IQ", f.read(12))
            if self.flags & 1:
                x = Locked("Gói .pck của game này được mã hoá.")
                x.engine = f"Godot {self.major}.{self.minor}"
                raise x
            if self.ver >= 3:
                f.seek(self.start + struct.unpack("<Q", f.read(8))[0])
            else:
                f.seek(64, 1)
            rel = self.start if self.ver == 1 and self.start else 0
            if self.ver >= 2:
                rel = self.start if self.flags & 2 else 0
            n = struct.unpack("<I", f.read(4))[0]
            self.files = {}
            for _ in range(n):
                ln = struct.unpack("<I", f.read(4))[0]
                name = f.read(ln).rstrip(b"\0").decode("utf-8")
                pos = f.tell()          # vị trí của offset/size/md5 để sửa tại chỗ
                off, size = struct.unpack("<QQ", f.read(16))
                f.read(16)
                fl = struct.unpack("<I", f.read(4))[0] if self.ver >= 2 else 0
                self.files[name] = (off + self.base + rel, size, pos, fl)
            self.rel = rel

    @staticmethod
    def _find(f):
        if f.read(4) == MAGIC:
            return 0
        f.seek(-4, 2)
        if f.read(4) != MAGIC:
            return None
        f.seek(-12, 2)
        size = struct.unpack("<Q", f.read(8))[0]
        f.seek(-12 - size, 2)
        start = f.tell()
        return start if f.read(4) == MAGIC else None

    def read(self, name):
        off, size, _, fl = self.files[name]
        if fl & 1:
            raise Locked("File trong .pck bị mã hoá.")
        with open(self.path, "rb") as f:
            f.seek(off)
            return f.read(size)

    def patched(self, new):
        """Nối file mới vào cuối rồi trỏ lại mục lục."""
        raw = bytearray(self.path.read_bytes())
        tail = b""
        if self.start:
            tail = bytes(raw[-12:])
            del raw[-12:]
        for name, data in new.items():
            raw += b"\0" * (-len(raw) % 32)
            pos = self.files[name][2]
            struct.pack_into("<QQ", raw, pos, len(raw) - self.base - self.rel, len(data))
            raw[pos + 16:pos + 32] = hashlib.md5(data).digest()
            raw += data
        if tail:
            raw += struct.pack("<Q", len(raw) - self.start) + MAGIC
        return bytes(raw)


class Translation:
    """Tài nguyên nhị phân PHashTranslation / OptimizedTranslation."""

    def __init__(self, data):
        self.data = data
        if data[:4] != b"RSRC":
            raise ToolError("Định dạng .translation lạ (có thể bị nén).")
        self.props = {}
        self._parse()
        if "bucket_table" not in self.props:
            raise ToolError("Bảng dịch chưa tối ưu, chưa hỗ trợ.")

    def _parse(self):
        d = self.data
        p = 4
        u32 = lambda o: struct.unpack_from("<I", d, o)[0]
        fmt = u32(p + 16)
        p += 20
        n = u32(p); p += 4 + n                      # tên lớp
        p += 8                                      # importmeta
        if fmt >= 4:
            fl = u32(p); p += 4 + 8
            if fl & 8:
                n = u32(p); p += 4 + n
            p += 4 * 11
        else:
            p += 4 * 14
        names = []
        n = u32(p); p += 4
        for _ in range(n):
            ln = u32(p); names.append(d[p + 4:p + 4 + ln].rstrip(b"\0").decode()); p += 4 + ln
        n = u32(p); p += 4
        for _ in range(n):                          # tài nguyên ngoài
            for _ in range(2):
                ln = u32(p); p += 4 + ln
            if fmt >= 4 and fl & 2:
                p += 8
        n = u32(p); p += 4
        off = 0
        for _ in range(n):
            ln = u32(p); p += 4 + ln
            off = struct.unpack_from("<Q", d, p)[0]; p += 8
        p = off
        ln = u32(p); self.cls = d[p + 4:p + 4 + ln].rstrip(b"\0").decode(); p += 4 + ln
        n = u32(p); p += 4
        for _ in range(n):
            name = names[u32(p)]; t = u32(p + 4); p += 8
            start = p
            if t == 5:                               # String
                ln = u32(p); self.props[name] = ("s", start, d[p + 4:p + 4 + ln].rstrip(b"\0").decode()); p += 4 + ln
            elif t in (31, 32):                      # PackedByteArray / PackedInt32Array
                ln = u32(p); size = ln * (4 if t == 32 else 1)
                self.props[name] = ("b" if t == 31 else "i", start, d[p + 4:p + 4 + size])
                p += 4 + size + (-size % 4)
            elif t == 1:
                self.props[name] = ("n", start, None)
            elif t in (2, 3, 4):
                p += 4
            else:
                raise ToolError(f"Kiểu dữ liệu {t} trong .translation chưa hỗ trợ.")

    def strings(self):
        """[(vị trí ô trong bucket_table, chuỗi)]"""
        b = struct.unpack(f"<{len(self.props['bucket_table'][2]) // 4}i", self.props["bucket_table"][2])
        h = struct.unpack(f"<{len(self.props['hash_table'][2]) // 4}i", self.props["hash_table"][2])
        blob, out = self.props["strings"][2], []
        for start in sorted({x for x in h if x != -1}):
            for k in range(b[start]):
                q = start + 2 + k * 4
                _, off, comp, size = b[q:q + 4]
                raw = blob[off:off + comp]
                raw = raw if comp == size else decompress(raw)
                out.append((q, raw.rstrip(b"\0").decode("utf-8", "replace")))
        return out

    def rebuild(self, tr):
        b = list(struct.unpack(f"<{len(self.props['bucket_table'][2]) // 4}i", self.props["bucket_table"][2]))
        blob = bytearray()
        for q, s in self.strings():
            raw = tr.get(q, s).encode("utf-8") + b"\0"
            b[q + 1:q + 4] = [len(blob), len(raw), len(raw)]    # comp == size: không nén
            blob += raw
        new = {"bucket_table": struct.pack("<I", len(b)) + struct.pack(f"<{len(b)}i", *b),
               "strings": struct.pack("<I", len(blob)) + bytes(blob) + b"\0" * (-len(blob) % 4)}
        d, out, last = self.data, b"", 0
        for name in sorted(new, key=lambda n: self.props[n][1]):
            _, start, old = self.props[name]
            out += d[last:start] + new[name]
            last = start + 4 + len(old) + (-len(old) % 4)
        return out + d[last:]


class Godot(Engine):
    id, name = "godot", "Godot"

    @classmethod
    def detect(cls, root):
        for p in sorted(root.glob("*.pck"), key=lambda p: -p.stat().st_size) + sorted(root.glob("*.exe")):
            try:
                pck = Pck(p)
            except (ToolError, OSError, struct.error):
                continue
            e = cls(root)
            e.pck = pck
            e.name = f"Godot {pck.major}.{pck.minor}"
            return e

    def _tables(self):
        r = {}
        for n in self.pck.files:
            if n.endswith(".translation"):
                r.setdefault(n.rsplit(".", 2)[1], []).append(n)
        return r

    def langs(self):
        return {k: sum(len(Translation(self.pck.read(n)).strings()) for n in v) for k, v in self._tables().items()}

    def extract(self, lang):
        return [Entry(f"{n.rsplit('.', 2)[0]}|{q}", s)
                for n in self._tables()[lang] for q, s in Translation(self.pck.read(n)).strings()]

    def _ttf(self):
        return [n for n in self.pck.files if n.lower().endswith((".ttf", ".otf"))]

    def fonts(self):
        return [FontInfo(n, "ttf", len(fonts.missing(self.pck.read(n))), n.lower().endswith(".ttf")) for n in self._ttf()]

    def build(self, tr, lang, slot, out, fix_fonts, log):
        if slot != lang:
            raise ToolError("Godot: chỉ ghi đè lên chính ngôn ngữ đã xuất.")
        new = {}
        for n in self._tables()[slot]:
            pre = n.rsplit(".", 2)[0] + "|"
            new[n] = Translation(self.pck.read(n)).rebuild({int(k[len(pre):]): v for k, v in tr.items() if k.startswith(pre)})
        if fix_fonts:
            for n in self._ttf():
                if n.lower().endswith(".ttf"):
                    data, k = fonts.patch(self.pck.read(n))
                    if k:
                        new[n] = data
                        log(f"Font {n}: thêm {k} chữ")
        self.save(out, self.pck.path.relative_to(self.root), self.pck.patched(new))


ENGINE = Godot
