"""Test bằng dữ liệu tự tạo, không cần game thật. Chạy: python -m unittest discover tests"""
import io
import json
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

from viethoa import actions, core, fonts, live
from viethoa.engines import find_engine, love, renpy, unreal

QUIET = lambda *_: None


def make_font():
    """Font tối giản: mọi chữ ASCII là hình chữ nhật."""
    chars = [chr(c) for c in range(33, 127)]
    fb = FontBuilder(1000, isTTF=True)
    names = [".notdef"] + [f"g{ord(c)}" for c in chars]
    pen = TTGlyphPen(None)
    pen.moveTo((100, 0)); pen.lineTo((100, 500)); pen.lineTo((400, 500)); pen.lineTo((400, 0)); pen.closePath()
    g = pen.glyph()
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({ord(c): f"g{ord(c)}" for c in chars})
    fb.setupGlyf({n: g for n in names})
    fb.setupHorizontalMetrics({n: (500, 100) for n in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "T", "styleName": "R"})
    fb.setupOS2()
    fb.setupPost()
    b = io.BytesIO()
    fb.save(b)
    return b.getvalue()


class Core(unittest.TestCase):
    def test_escape(self):
        for s in ("a\nb", "C:\\new\\r", "x\\n", "\r\n", "{0}"):
            self.assertEqual(core.dec(core.enc(s)), s)

    def test_check(self):
        self.assertIsNone(core.check("Deal {0} <b>dmg</b>", "Gây <b>{0} sát thương</b>".replace("{0} ", "{0} ")))
        self.assertIn("thiếu", core.check("Deal {0}", "Gây"))
        self.assertIn("thừa", core.check("Deal", "Gây {0}"))

    def test_font(self):
        d = make_font()
        self.assertTrue(fonts.missing(d))
        new, n = fonts.patch(d)
        self.assertEqual(fonts.missing(new), [])
        self.assertEqual(n, len(fonts.missing(d)))


class Engines(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Game Thử"
        self.home = Path(self.tmp.name) / "du-an"
        self.root.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, rel, data):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())
        return p

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def cycle(self, engine, src, dst):
        """xuất -> dịch -> cài -> đọc lại -> cài lần nữa -> gỡ, và phải về đúng như cũ."""
        before = self.snapshot()
        p = actions.export(self.root, log=QUIET, home=self.home)
        text = "".join(f.read_text("utf-8") for f in sorted(p.todo.glob("phan_*.txt")))
        self.assertIn("|" + core.enc(src) + "\n", text)
        (p.done / "x.txt").write_text(text.replace("|" + core.enc(src) + "\n", "|" + core.enc(dst) + "\n"), "utf-8")
        for _ in range(2):
            actions.install(self.root, log=QUIET, home=self.home)
        e = find_engine(self.root)
        self.assertEqual(e.id, engine)
        self.assertNotEqual(before, self.snapshot())
        got = [x.text for x in e.extract(e.default_lang())]
        actions.uninstall(self.root, log=QUIET, home=self.home)
        self.assertEqual(before, self.snapshot())
        return got

    def test_love(self):
        src = 'return {\n a={name="Red Deck", text={"Win {C:red}#1#{}", "every \\"hand\\""}}, -- "chú thích"\n [\'k\']="It\'s on", n=3, t={{"One word"},{"Two words"}}}'
        self.assertEqual(love.rebuild(src, {}), src)
        b = io.BytesIO(b"MZ fake exe")
        b.seek(0, 2)
        with zipfile.ZipFile(b, "a") as z:
            z.writestr("main.lua", "")
            z.writestr("localization/en-us.lua", src)
            z.writestr("f.ttf", make_font())
        self.put("g.exe", b.getvalue())
        got = self.cycle("love", 'Win {C:red}#1#{}\nevery "hand"', 'Thắng {C:red}#1#{}\nmỗi "ván"')
        self.assertIn('Thắng {C:red}#1#{}\nmỗi "ván"', got)
        self.assertIn("It's on", got)

    def locres(self):
        S = ["Start game", "Khác"]
        s = lambda x: unreal.fstr(x)
        import struct
        body = struct.pack("<II", 2, 1) + struct.pack("<I", 1) + s("NS") + struct.pack("<I", 2)
        for i in range(2):
            body += struct.pack("<I", 7) + s(f"K{i}") + struct.pack("<Ii", 9, i)
        head = unreal.LOCRES + b"\x03" + struct.pack("<q", 25 + len(body))
        return head + body + struct.pack("<I", 2) + b"".join(s(x) + struct.pack("<i", 1) for x in S)

    def test_unreal(self):
        self.put("G/Content/Paks/a.pak", unreal.write_pak({
            "G/Content/Localization/Game/en/Game.locres": self.locres(), "G/Content/F.ufont": make_font()}))
        before = self.snapshot()
        p = actions.export(self.root, log=QUIET, home=self.home)
        text = (p.todo / "phan_001.txt").read_text("utf-8")
        (p.done / "x.txt").write_text(text.replace("Start game", "Bắt đầu"), "utf-8")
        actions.install(self.root, log=QUIET, home=self.home)
        k = unreal.Pak(self.root / "G/Content/Paks/pakchunk99-VietHoa-WindowsNoEditor_P.pak")
        loc = unreal.Locres(k.read("G/Content/Localization/Game/en/Game.locres"))
        self.assertEqual(unreal.LOCRES.hex(), "0e147475674a03fc4a15909dc3377f1b")
        self.assertEqual([x[1] for x in loc.items], ["Bắt đầu", "Khác"])
        self.assertEqual(fonts.missing(k.read("G/Content/F.ufont")), [])
        actions.uninstall(self.root, log=QUIET, home=self.home)
        self.assertEqual(before, self.snapshot())

    def test_unreal_locked(self):
        d = bytearray(unreal.write_pak({"a.txt": b"x"}))
        d[-45], d[-40] = 1, 4                        # cờ "mục lục mã hoá" có từ bản 4
        self.put("G/Content/Paks/a.pak", bytes(d))
        with self.assertRaises(core.Locked):
            find_engine(self.root)

    def test_locked_game_still_opens(self):
        """Gói bị mã hoá hay hỏng thì mất phần Việt hoá thôi, cheat và save vẫn phải mở được."""
        from viethoa import web
        head = b"GDPC" + struct.pack("<5I", 3, 4, 6, 0, 3) + bytes(88)
        self.put("game.pck", head)
        app = web.App(self.home)
        try:
            app.api_open(str(self.root))
            self.assertEqual(app.game["engine"], "Godot 4.6")
            self.assertIn("mã hoá", app.game["locked"])
            with self.assertRaises(core.Locked):
                actions.scan(self.root, QUIET, home=self.home)
            with mock.patch.object(web, "find_engine", side_effect=ValueError("hỏng")):
                app.api_open(str(self.root))
            self.assertIn("hỏng", app.game["locked"])
        finally:
            app.quit.set()

    def test_rpgmaker(self):
        self.put("www/js/x.js", "")
        self.put("www/data/System.json", json.dumps({"gameTitle": "My Game", "terms": {"basic": ["Level"]}, "battleback1Name": "Forest"}))
        self.put("www/data/Map001.json", json.dumps({"displayName": "", "events": [None, {"name": "EV001", "pages": [{"list": [
            {"code": 401, "parameters": ["Hello \\C[2]hero\\C[0]!"]}, {"code": 102, "parameters": [["Yes", "No"], 1]},
            {"code": 356, "parameters": ["PluginCommand stuff"]}]}]}]}))
        got = self.cycle("rpgmaker", "Hello \\C[2]hero\\C[0]!", "Chào \\C[2]anh hùng\\C[0]!")
        self.assertIn("Chào \\C[2]anh hùng\\C[0]!", got)
        self.assertNotIn("PluginCommand stuff", got)
        self.assertNotIn("Forest", got)
        self.assertNotIn("EV001", got)

    def test_renpy(self):
        (self.root / "renpy").mkdir()
        self.put("game/script.rpy", 'define e = Character("Eileen")\nlabel start:\n    scene bg "x y"\n    e happy "You\'ve \\"won\\" a cat."\n    menu:\n        "Go home" if ok:\n            jump a\n    "Just narration."\n')
        e = renpy.RenPy.detect(self.root)
        self.assertEqual([x.text for x in e.extract("")], ['You\'ve "won" a cat.', "Go home", "Just narration."])
        before = self.snapshot()
        p = actions.export(self.root, log=QUIET, home=self.home)
        (p.done / "x.txt").write_text("T00001|Về nhà", "utf-8")
        actions.install(self.root, log=QUIET, home=self.home)
        self.assertEqual(json.loads((self.root / "game/zz_viethoa.json").read_text("utf-8")), {"Go home": "Về nhà"})
        actions.uninstall(self.root, log=QUIET, home=self.home)
        self.assertEqual(before, self.snapshot())

    def test_text(self):
        self.put("lang/en/ui.json", json.dumps({"a.b": {"T": ["Play now", "Quit"]}}))
        self.put("lang/fr/ui.json", json.dumps({"a.b": {"T": ["Jouer", "Quitter"]}}))
        self.assertIn("Chơi luôn", self.cycle("text", "Play now", "Chơi luôn"))

    def test_ids_stable(self):
        """Game cập nhật thêm câu ở đầu: bản dịch cũ vẫn phải khớp đúng câu."""
        f = self.put("lang/en/ui.json", json.dumps({"b": "Play now", "c": "Quit game"}))
        p = actions.export(self.root, log=QUIET, home=self.home)
        (p.done / "x.txt").write_text("T00000|Chơi\nT00001|Thoát", "utf-8")
        f.write_text(json.dumps({"a": "Brand new", "b": "Play now", "c": "Quit game"}), "utf-8")
        actions.export(self.root, log=QUIET, home=self.home)
        self.assertEqual((p.todo / "phan_001.txt").read_text("utf-8"), "T00002|Brand new\n")
        actions.install(self.root, log=QUIET, home=self.home)
        self.assertEqual(json.loads(f.read_text("utf-8")), {"a": "Brand new", "b": "Chơi", "c": "Thoát"})

    def test_live(self):
        """Unity bị khoá: tự chuyển sang dịch lúc chạy, gom chữ, nạp bản dịch, gỡ sạch."""
        exe = bytearray(256)
        exe[60:64] = (128).to_bytes(4, "little")
        exe[132:134] = (0x8664).to_bytes(2, "little")
        self.put("G.exe", bytes(exe))
        self.put("G_Data/globalgamemanagers", b"\0" * 20 + b"2022.3.62f3" + b"\0" * 99)
        self.put("G_Data/StreamingAssets/a.bundle", b"\0" * 37 + b"UnityFS" + b"\0" * 300)
        before = self.snapshot()
        fake = lambda name, log: {"winhttp.dll": b"x", "BepInEx/core/a.dll": b"a"} if name == "x64" else \
            {"BepInEx/plugins/XUnity.AutoTranslator/b.dll": b"b"}
        old, live.fetch = live.fetch, fake
        try:
            self.assertIsNone(actions.export(self.root, log=QUIET, home=self.home))
            if Path("/proc/self/fd").is_dir():       # không được giữ file nào của game mở
                held = [str(p.resolve()) for p in Path("/proc/self/fd").iterdir()]
                self.assertFalse([h for h in held if "G_Data" in h])
            auto = self.put(live.AUTO, "\ufeffStart Game=Start Game\n<color\\=red>Gain {{A}}\\nnow=<color\\=red>Gain {{A}}\\nnow\n")
            p = actions.export(self.root, log=QUIET, home=self.home)
            self.assertIn("T00001|<color=red>Gain {{A}}\\nnow", (p.todo / "phan_001.txt").read_text("utf-8"))
            (p.done / "x.txt").write_text("T00000|Bắt đầu\nT00001|<color=red>Được {{A}}\\nngay", "utf-8")
            actions.install(self.root, log=QUIET, home=self.home)
            self.assertEqual((self.root / live.OURS).read_text("utf-8").splitlines(),
                             ["<color\\=red>Gain {{A}}\\nnow=<color\\=red>Được {{A}}\\nngay", "Start Game=Bắt đầu"])
            auto.write_text("Bắt đầu=Bắt đầu\nShop=Shop\n", "utf-8")
            actions.export(self.root, log=QUIET, home=self.home)
            self.assertEqual((p.todo / "phan_001.txt").read_text("utf-8"), "T00002|Shop\n")
            actions.uninstall(self.root, log=QUIET, home=self.home)
        finally:
            live.fetch = old
        self.assertEqual(before, self.snapshot())

    def test_steam_update_kept(self):
        """Steam cập nhật file sau khi cài: gỡ ra không được đè bản cũ lên."""
        f = self.put("lang/en/ui.json", json.dumps({"a": "Play now"}))
        p = actions.export(self.root, log=QUIET, home=self.home)
        (p.done / "x.txt").write_text("T00000|Chơi", "utf-8")
        actions.install(self.root, log=QUIET, home=self.home)
        f.write_text('{"a": "New version"}', "utf-8")
        actions.uninstall(self.root, log=QUIET, home=self.home)
        self.assertEqual(f.read_text("utf-8"), '{"a": "New version"}')


if __name__ == "__main__":
    unittest.main()
