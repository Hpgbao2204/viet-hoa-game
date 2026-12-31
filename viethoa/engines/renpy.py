"""Ren'Py: đọc .rpy (rời hoặc trong .rpa), chèn bản dịch bằng say_menu_text_filter, không sửa kịch bản gốc."""
import json
import pickle
import re
import zlib

from ..core import Entry
from . import Engine, ToolError

STR = r'"((?:\\.|[^"\\])*)"'
SAY = re.compile(rf"^\s+(?:[A-Za-z_][\w.]*(?:\s+[\w-]+)*\s+|{STR}\s+)?{STR}(?:\s+(?:nointeract|with\s+\w+))*\s*(?:#.*)?$")
MENU = re.compile(rf"^\s+{STR}(?:\s*\([^)]*\))?(?:\s+if\s+.+)?\s*:\s*(?:#.*)?$")
UND = re.compile(rf"\b_\(\s*{STR}\s*\)")
SKIP = re.compile(r"^\s*(?:scene|show|hide|play|stop|queue|image|define|default|\$|style|add|key|use|voice|imagebutton|idle|hover|background|font)\b")


class _Safe(pickle.Unpickler):
    def find_class(self, module, name):
        raise ToolError("Mục lục .rpa chứa dữ liệu lạ, dừng cho an toàn.")


def rpa(path):
    """Đọc mục lục gói RPA-3.0/2.0 tiêu chuẩn: {tên: (offset, độ dài, đầu)}"""
    import io
    with open(path, "rb") as f:
        head = f.readline().split()
        if head[:1] not in ([b"RPA-3.0"], [b"RPA-2.0"]):
            raise ToolError(f"{path.name}: kiểu gói lạ, không đọc.")
        key = 0
        for k in head[2:]:
            key ^= int(k, 16)
        f.seek(int(head[1], 16))
        idx = _Safe(io.BytesIO(zlib.decompress(f.read())), encoding="latin1").load()
    return {n: (v[0][0] ^ key, v[0][1] ^ key, v[0][2].encode("latin1") if len(v[0]) > 2 and isinstance(v[0][2], str) else (v[0][2] if len(v[0]) > 2 else b""))
            for n, v in idx.items()}


def unesc(s):
    return re.sub(r"\\(.)", lambda m: "\n" if m[1] == "n" else m[1], s)


class RenPy(Engine):
    id, name = "renpy", "Ren'Py"

    @classmethod
    def detect(cls, root):
        if (root / "renpy").is_dir() and (root / "game").is_dir():
            e = cls(root)
            return e

    def _scripts(self):
        g, r = self.root / "game", {}
        for a in sorted(g.glob("*.rpa")):
            try:
                idx = rpa(a)
            except ToolError:
                continue
            with open(a, "rb") as f:
                for n, (off, size, pre) in idx.items():
                    if n.endswith(".rpy"):
                        f.seek(off)
                        r[n] = pre + f.read(size - len(pre))
        for p in g.rglob("*.rpy"):
            r[p.relative_to(g).as_posix()] = p.read_bytes()
        return {n: d.decode("utf-8-sig") for n, d in r.items() if not n.startswith(("tl/", "zz_viethoa"))}

    def extract(self, lang):
        seen, out = set(), []
        for n, s in sorted(self._scripts().items()):
            for line in s.splitlines():
                got = [m[1] for m in UND.finditer(line)]
                if not got and not SKIP.match(line):
                    m = MENU.match(line) or SAY.match(line)
                    if m:
                        got = [m[m.lastindex]]
                for t in map(unesc, got):
                    if t and t not in seen:
                        seen.add(t)
                        out.append(Entry(t, t, n))
        return out

    def langs(self):
        return {"goc": len(self.extract(""))}

    def notes(self):
        if not self._scripts():
            return ["Game chỉ có .rpyc (kịch bản đã biên dịch), chưa hỗ trợ."]
        return ["Font chữ Ren'Py mặc định (DejaVuSans) có sẵn tiếng Việt; font riêng của game thì cần xem lại."]

    def build(self, tr, lang, slot, out, fix_fonts, log):
        body = json.dumps(tr, ensure_ascii=False, indent=1)
        self.save(out, "game/zz_viethoa.json", body.encode("utf-8"))
        self.save(out, "game/zz_viethoa.rpy", b'''init 999 python:
    import json as _vh_json
    _vh_map = _vh_json.loads(renpy.file("zz_viethoa.json").read().decode("utf-8"))
    _vh_old = config.say_menu_text_filter
    def _vh_filter(s):
        if _vh_old:
            s = _vh_old(s)
        return _vh_map.get(s, s)
    config.say_menu_text_filter = _vh_filter
''')


ENGINE = RenPy
