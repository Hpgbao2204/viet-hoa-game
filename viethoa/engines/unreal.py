"""Unreal Engine 4/5: đọc .locres và font trong .pak không mã hoá, đóng thành pak vá (_P)."""
import hashlib
import re
import struct
import zlib
from pathlib import PurePosixPath

from .. import fonts
from ..core import Entry
from . import Engine, FontInfo, Locked, ToolError

PAK_MAGIC = 0x5A6F12E1
LOCRES = struct.pack("<4I", 0x7574140E, 0xFC034A67, 0x9D90154A, 0x1B7F37C3)
CULTURE = re.compile(r"Localization/([^/]+)/([^/]+)/[^/]+\.locres$", re.I)


class Pak:
    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 300))
            tail = f.read()
            i = tail.rfind(struct.pack("<I", PAK_MAGIC))
            if i < 0:
                raise ToolError("không phải pak")
            self.ver, off, ln = struct.unpack("<IQQ", tail[i + 4:i + 24])
            if self.ver >= 4 and tail[i - 1]:
                x = Locked("File .pak của game này được mã hoá.")
                x.engine = "Unreal"
                raise x
            names = tail[i + 44 + (1 if self.ver == 9 else 0):]
            self.methods = ["None"] + [names[k:k + 32].rstrip(b"\0").decode("latin1") for k in range(0, len(names) - 31, 32)]
            if self.ver < 8:
                self.methods = ["None", "Zlib", "Gzip", "Custom"]
            f.seek(off)
            idx = f.read(ln)
            self.files = {}
            (self._index_new if self.ver >= 10 else self._index_old)(f, idx)

    @staticmethod
    def _str(b, p):
        n = struct.unpack_from("<i", b, p)[0]
        p += 4
        if n < 0:
            return b[p:p - 2 * n].decode("utf-16le")[:-1], p - 2 * n
        return b[p:p + n].decode("latin1")[:-1], p + n

    @staticmethod
    def _join(mount, name):
        return (mount + name).replace("../../../", "").lstrip("/")

    def _index_old(self, f, b):
        mount, p = self._str(b, 0)
        n = struct.unpack_from("<I", b, p)[0]
        p += 4
        for _ in range(n):
            name, p = self._str(b, p)
            off, size, usize = struct.unpack_from("<QQQ", b, p)
            p += 24
            m = struct.unpack_from("<I", b, p)[0]
            p += 4 + 20 + (8 if self.ver < 2 else 0)
            blocks, bs, encr = [], 0, 0
            if self.ver >= 3:
                if m:
                    k = struct.unpack_from("<I", b, p)[0]
                    p += 4
                    blocks = [struct.unpack_from("<QQ", b, p + 16 * j) for j in range(k)]
                    p += 16 * k
                encr, bs = struct.unpack_from("<BI", b, p)
                p += 5
            self.files[self._join(mount, name)] = (off, size, usize, m, len(blocks), encr & 1)

    def _index_new(self, f, b):
        mount, p = self._str(b, 0)
        p += 4 + 8
        for full in (0, 1):
            has = struct.unpack_from("<I", b, p)[0]
            p += 4
            if has:
                off, size = struct.unpack_from("<QQ", b, p)
                p += 36
            if full and not has:
                raise ToolError("Pak không kèm danh sách tên file.")
        n = struct.unpack_from("<I", b, p)[0]
        enc = b[p + 4:p + 4 + n]
        f.seek(off)
        d = f.read(size)
        q = 4
        for _ in range(struct.unpack_from("<I", d, 0)[0]):
            folder, q = self._str(d, q)
            k = struct.unpack_from("<I", d, q)[0]
            q += 4
            for _ in range(k):
                name, q = self._str(d, q)
                at = struct.unpack_from("<i", d, q)[0]
                q += 4
                if at >= 0:
                    self.files[self._join(mount, folder.lstrip("/") + name)] = self._entry(enc, at)

    @staticmethod
    def _entry(b, p):
        fl = struct.unpack_from("<I", b, p)[0]
        p += 4
        if fl & 0x3F == 0x3F:
            p += 4
        vals = []
        for bit in (31, 30):
            if fl >> bit & 1:
                vals.append(struct.unpack_from("<I", b, p)[0]); p += 4
            else:
                vals.append(struct.unpack_from("<Q", b, p)[0]); p += 8
        off, usize = vals
        m, size = fl >> 23 & 0x3F, usize
        if m:
            size = struct.unpack_from("<I" if fl >> 29 & 1 else "<Q", b, p)[0]
        return off, size, usize, m, fl >> 6 & 0xFFFF, fl >> 22 & 1

    def read(self, name):
        off, size, usize, m, nblocks, encr = self.files[name]
        if encr:
            raise Locked("File trong .pak bị mã hoá.")
        with open(self.path, "rb") as f:
            f.seek(off)
            head = f.read(53 + 4 + 16 * nblocks + 64)
            hs = 24 + 4 + 20
            if not m:
                f.seek(off + hs + (5 if self.ver >= 3 else 0))
                return f.read(usize)
            method = self.methods[m] if m < len(self.methods) else "?"
            if method not in ("Zlib", "Gzip"):
                raise ToolError(f"Kiểu nén {method} chưa hỗ trợ.")
            k = struct.unpack_from("<I", head, hs)[0]
            blocks = [struct.unpack_from("<QQ", head, hs + 4 + 16 * j) for j in range(k)]
            rel = off if self.ver >= 5 else 0
            out = b""
            for a, z in blocks:
                f.seek(rel + a)
                out += zlib.decompress(f.read(z - a), 47)
            return out


def fstr(s):
    if s.isascii():
        return struct.pack("<i", len(s) + 1) + s.encode() + b"\0"
    e = s.encode("utf-16le") + b"\0\0"
    return struct.pack("<i", -(len(e) // 2)) + e


def write_pak(files):
    ent = lambda off, raw: struct.pack("<QQQI", off, len(raw), len(raw), 0) + hashlib.sha1(raw).digest() + struct.pack("<BI", 0, 0)
    out, idx = bytearray(), fstr("../../../") + struct.pack("<I", len(files))
    for name, raw in files.items():
        idx += fstr(name) + ent(len(out), raw)
        out += ent(0, raw) + raw
    off = len(out)
    return bytes(out + idx + b"\0" + struct.pack("<IIQQ", PAK_MAGIC, 3, off, len(idx)) + hashlib.sha1(idx).digest())


class Locres:
    def __init__(self, b):
        self.b = b
        if b[:16] != LOCRES:
            raise ToolError("Bản .locres quá cũ, chưa hỗ trợ.")
        self.ver = b[16]
        if self.ver not in (1, 2, 3):
            raise ToolError(f"Bản .locres {self.ver} chưa hỗ trợ.")
        self.so = struct.unpack_from("<q", b, 17)[0]
        p = self.so
        n = struct.unpack_from("<I", b, p)[0]
        p += 4
        S = []
        for _ in range(n):
            s, p = Pak._str(b, p) if struct.unpack_from("<i", b, p)[0] else ("", p + 4)
            S.append(s)
            p += 4 if self.ver >= 2 else 0
        p = 25 + (4 if self.ver >= 2 else 0)
        h = 4 if self.ver >= 2 else 0
        n = struct.unpack_from("<I", b, p)[0]
        p += 4
        self.items = []
        for _ in range(n):
            ns, p = self._key(b, p + h)
            k = struct.unpack_from("<I", b, p)[0]
            p += 4
            for _ in range(k):
                key, p = self._key(b, p + h)
                self.items.append((f"{ns}/{key}", S[struct.unpack_from("<i", b, p + 4)[0]], p + 4))
                p += 8

    @staticmethod
    def _key(b, p):
        return ("", p + 4) if not struct.unpack_from("<i", b, p)[0] else Pak._str(b, p)

    def rebuild(self, tr):
        b, idx, cnt = bytearray(self.b[:self.so]), {}, []
        for key, s, pos in self.items:
            v = tr.get(key, s)
            i = idx.setdefault(v, len(idx))
            if i == len(cnt):
                cnt.append(0)
            cnt[i] += 1
            struct.pack_into("<i", b, pos, i)
        b += struct.pack("<I", len(idx))
        for s, i in idx.items():
            b += fstr(s) + (struct.pack("<i", cnt[i]) if self.ver >= 2 else b"")
        return bytes(b)


class Unreal(Engine):
    id, name = "unreal", "Unreal Engine"

    @classmethod
    def detect(cls, root):
        dirs = [d for d in root.glob("*/Content/Paks") if d.parts[-3] != "Engine"]
        if not dirs:
            return None
        e = cls(root)
        e.dir = dirs[0]
        e.paks, lock, bad = [], None, None
        for p in sorted(e.dir.glob("*.pak")):
            if "VietHoa" in p.name:
                continue
            try:
                e.paks.append(Pak(p))
            except Locked as x:
                lock = x
            except ToolError as x:
                bad = x
        if not e.paks:
            raise lock or bad or ToolError("Không đọc được file .pak nào.")
        e.where = {n: k for k in e.paks for n in k.files}
        return e

    def _loc(self):
        r = {}
        for n in self.where:
            m = CULTURE.search(n)
            if m and not n.startswith("Engine/"):
                r.setdefault(m[2], []).append(n)
        return r

    def langs(self):
        r = {}
        for lang, names in self._loc().items():
            r[lang] = sum(len(Locres(self.where[n].read(n)).items) for n in names)
        return r

    def _target(self, n):
        return CULTURE.search(n)[1]

    def extract(self, lang):
        return [Entry(f"{self._target(n)}|{k}", s) for n in self._loc()[lang]
                for k, s, _ in Locres(self.where[n].read(n)).items]

    def _fonts(self):
        return [n for n in self.where if n.lower().endswith((".ufont", ".ttf", ".otf")) and not n.startswith("Engine/")]

    def fonts(self):
        r = []
        for n in self._fonts():
            data = self.where[n].read(n)
            try:
                r.append(FontInfo(PurePosixPath(n).name, "ttf", len(fonts.missing(data)), b"glyf" in data[:600]))
            except Exception:
                r.append(FontInfo(PurePosixPath(n).name, "?", -1, False))
        return r

    def notes(self):
        r = []
        if list(self.dir.glob("*.sig")):
            r.append("Game có file .sig (kiểm tra chữ ký): pak vá có thể bị game từ chối.")
        if list(self.dir.glob("*.utoc")):
            r.append("Game dùng IoStore: chữ trong .pak vẫn sửa được, chữ trong .utoc thì không.")
        return r

    def build(self, tr, lang, slot, out, fix_fonts, log):
        new = {}
        for n in self._loc()[slot]:
            pre = self._target(n) + "|"
            new[n] = Locres(self.where[n].read(n)).rebuild({k[len(pre):]: v for k, v in tr.items() if k.startswith(pre)})
        if fix_fonts:
            for n in self._fonts():
                try:
                    data, k = fonts.patch(self.where[n].read(n))
                except Exception as x:
                    log(f"Font {PurePosixPath(n).name}: bỏ qua ({x})")
                    continue
                if k:
                    new[n] = data
                    log(f"Font {PurePosixPath(n).name}: thêm {k} chữ")
        rel = (self.dir / "pakchunk99-VietHoa-WindowsNoEditor_P.pak").relative_to(self.root)
        self.save(out, rel, write_pak(new))


ENGINE = Unreal
