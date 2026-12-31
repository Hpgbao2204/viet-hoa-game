"""RPG Maker MV/MZ: chữ nằm trong data/*.json."""
import json
import re

from .. import fonts
from ..core import Entry
from . import Engine, FontInfo
from .textfiles import json_set

FIELDS = {"name", "description", "message1", "message2", "message3", "message4", "nickname", "profile", "displayName"}
FILES = ("Actors", "Classes", "Skills", "Items", "Weapons", "Armors", "Enemies", "States")


def walk(x, name, path=()):
    """Chỉ lấy đúng chỗ có chữ người chơi thấy, tránh đụng tên file và lệnh plugin."""
    if isinstance(x, dict):
        if "code" in x and "parameters" in x:
            c, p = x["code"], x["parameters"]
            if c in (401, 405) and p and isinstance(p[0], str):
                yield path + ("parameters", 0), p[0]
            elif c == 102:
                for i, s in enumerate(p[0]):
                    yield path + ("parameters", 0, i), s
            elif c == 101 and len(p) > 4 and p[4]:
                yield path + ("parameters", 4), p[4]
            return
        for k, v in x.items():
            if isinstance(v, str):
                if (name in FILES and k in FIELDS) or (k == "displayName" and name.startswith("Map")) or \
                        (name == "System" and k in ("gameTitle", "currencyUnit")):
                    yield path + (k,), v
            elif name == "System" and k in ("terms", "elements", "skillTypes", "weaponTypes", "armorTypes", "equipTypes"):
                yield from _all(v, path + (k,))
            else:
                yield from walk(v, name, path + (k,))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from walk(v, name, path + (i,))


def _all(x, path):
    if isinstance(x, str):
        yield path, x
    elif isinstance(x, (dict, list)):
        for k, v in x.items() if isinstance(x, dict) else enumerate(x):
            yield from _all(v, path + (k,))


class RpgMaker(Engine):
    id, name = "rpgmaker", "RPG Maker MV/MZ"

    @classmethod
    def detect(cls, root):
        for d in (root / "www", root):
            if (d / "data/System.json").exists() and (d / "js").exists():
                e = cls(root)
                e.dir = d
                return e

    def _files(self):
        return [p for p in sorted((self.dir / "data").glob("*.json")) if
                re.fullmatch(r"Map\d+|CommonEvents|Troops|System|" + "|".join(FILES), p.stem)]

    def extract(self, lang):
        out = []
        for p in self._files():
            for path, s in walk(json.loads(p.read_text("utf-8-sig")), p.stem):
                if s:
                    out.append(Entry(p.stem + "|" + "\x1f".join(map(str, path)), s))
        return out

    def langs(self):
        return {"goc": len(self.extract(""))}

    def _ttf(self):
        return [p for p in (self.dir / "fonts").glob("*") if p.suffix.lower() in (".ttf", ".otf")] if (self.dir / "fonts").exists() else []

    def fonts(self):
        return [FontInfo(p.name, "ttf", len(fonts.missing(p.read_bytes())), p.suffix.lower() == ".ttf") for p in self._ttf()]

    def build(self, tr, lang, slot, out, fix_fonts, log):
        for p in self._files():
            mine = {k.split("|", 1)[1]: v for k, v in tr.items() if k.split("|", 1)[0] == p.stem}
            if mine:
                x = json.loads(p.read_text("utf-8-sig"))
                json_set(x, mine)
                self.save(out, p.relative_to(self.root), json.dumps(x, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        if fix_fonts:
            for p in self._ttf():
                data, k = fonts.patch(p.read_bytes())
                if k:
                    self.save(out, p.relative_to(self.root), data)
                    log(f"Font {p.name}: thêm {k} chữ")


ENGINE = RpgMaker
