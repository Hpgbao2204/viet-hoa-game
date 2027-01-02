import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from viethoa import library, live, web  # noqa: E402
from viethoa.cheat import lz, saves  # noqa: E402
from viethoa.cheat.session import Session  # noqa: E402
from viethoa.core import Locked, ToolError  # noqa: E402

WIN = sys.platform == "win32"
TMP = Path(tempfile.mkdtemp())


def build(bits):
    out = TMP / f"game{bits}.exe"
    if not out.exists():
        src = str(HERE / "game_gia.c")
        if WIN:
            arch = "x86_64" if bits == 64 else "x86"
            cmd = [sys.executable, "-m", "ziglang", "cc", "-target", f"{arch}-windows-gnu", "-O1", "-o", str(out), src]
        else:
            cmd = ["cc", "-O1", "-o", str(out), src]
        subprocess.run(cmd, check=True, capture_output=True)
    return out


class Game:
    def __init__(self, bits=64):
        self.p = subprocess.Popen([str(build(bits))], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.p.stdout.readline()

    def __call__(self, cmd, x=0):
        self.p.stdin.write(f"{cmd} {x}\n")
        self.p.stdin.flush()
        return self.p.stdout.readline().strip()

    def mem(self):
        if WIN:
            from viethoa.cheat.winmem import Process
            return Process(self.p.pid, "game.exe", None)
        from linuxmem import LinuxMem
        return LinuxMem(self.p.pid)

    def close(self):
        self.p.kill()
        self.p.wait()
        self.p.stdin.close()
        self.p.stdout.close()


class CheatTest(unittest.TestCase):
    bits = 64

    def setUp(self):
        self.g = Game(self.bits)
        self.addCleanup(self.g.close)

    def session(self, store=None):
        s = Session(self.g.mem(), store=store)
        self.addCleanup(s.close)
        return s

    def test_tien_that(self):
        """Đúng 3 bản gốc cộng 1 bản hiển thị, sửa xong mua được đồ, không sửa lây chỉ số khác."""
        s = self.session()
        s.guided_step(137)
        self.g("tieu", 9)
        s.guided_step(128)
        self.g("tieu", 17)
        self.assertEqual(s.guided_step(111), 4)
        it = s.keep("Tiền")
        s.set(it, 5000)
        self.assertEqual(self.g("tieu", 4000), "duoc 1000")
        s.add(it, 500)
        self.assertTrue(self.g("xem").startswith("1500 1500 1500 1500"))
        s.set_lock(it, "giu")
        self.assertEqual(self.g("tieu", 700), "duoc 800")
        time.sleep(4)
        self.assertTrue(self.g("xem").startswith("1500 1500 1500 1500"), self.g("xem"))
        s.set_lock(it, "khong_giam")
        self.g("tieu", -300)
        time.sleep(4)
        self.assertTrue(self.g("xem").startswith("1800 1800 1800 1800"), self.g("xem"))
        s.set_lock(it, None)
        self.assertEqual(self.g("ktra"), "hong 0")
        self.assertIsNone(s.error)

    def test_mo_lai_game(self):
        store = Path(tempfile.mkdtemp()) / "ct.json"
        s = self.session(store)
        s.guided_step(137)
        self.g("tieu", 9)
        s.guided_step(128)
        self.g("tieu", 17)
        self.assertEqual(s.guided_step(111), 4)
        s.keep("Tiền")
        g2 = Game(self.bits)
        self.addCleanup(g2.close)
        g2("tieu", 20)
        old, self.g = self.g, g2
        s2 = self.session(store)
        self.g = old
        s2.load()
        it = s2.items[0]
        if it.lost:
            s2.again(it, 117)
        self.assertEqual((len(it.copies), it.value(s2.sc)), (4, 117))
        s2.set(it, 900)
        self.assertEqual(g2("tieu", 800), "duoc 100")
        self.assertEqual(g2("ktra"), "hong 0")

    def test_thieu_ban_thi_khong_sua(self):
        store = Path(tempfile.mkdtemp()) / "ct.json"
        s = self.session(store)
        s.guided_step(137)
        self.g("tieu", 9)
        s.guided_step(128)
        it = s.keep("Tiền")
        d = json.loads(store.read_text("utf-8"))
        words = d[0]["ban"][0]["van"]["tu"]
        d[0]["ban"].append({"kieu": 0, "doi_cho": True, "van": {"tu": [None if w is None else w ^ 0x5A5A5A5A for w in words[:16]] + [7654321] * 18, "dll": []}})
        store.write_text(json.dumps(d), "utf-8")
        s2 = self.session(store)
        s2.load()
        it = s2.items[0]
        self.assertTrue(it.lost)
        with self.assertRaises(ToolError):
            s2.set(it, 999)
        self.assertTrue(self.g("xem").startswith("128 128 128 128"))

    def test_thanh_mau(self):
        s = self.session()
        s.unknown_step("chup")
        for cmd, x, what in (("danh", 7, "giam"), ("xem", 0, "dung_yen"), ("danh", 3, "giam"), ("hoi", 5, "tang"),
                             ("xem", 0, "dung_yen"), ("danh", 1.5, "giam"), ("hoi", 2, "tang")):
            self.g(cmd, x)
            n = s.unknown_step(what)
        for _ in range(8):                           # còn nhiều thì dò tiếp như lúc chơi thật
            if n <= 40:
                break
            for cmd, what in (("danh", "giam"), ("hoi", "tang"), ("xem", "dung_yen")):
                self.g(cmd, 3)
                n = s.unknown_step(what)
        self.assertLessEqual(n, 40)
        rows = s.found()
        i = next(i for i, c in enumerate(rows) if c.get(s.mem) == 75.5)
        s.set(s.keep("Máu", [i]), 999)
        self.assertEqual(self.g("danh", 9), "990.0")

    def test_nhap_sai(self):
        s = self.session()
        s.guided_step(137)
        with self.assertRaises(ToolError):
            s.guided_step(137)
        with self.assertRaises(ToolError):
            s.guided_step(1)


@unittest.skipUnless(WIN, "chỉ Windows")
class Cheat32Test(CheatTest):
    bits = 32


class GodotTest(unittest.TestCase):
    def test_hai_lan_la_ra(self):
        """Kiểu Eslabong: số nằm yên trong mảng Variant, quanh nó toàn số 0 với số nhỏ. Dò 2 lần phải ra và sửa được."""
        from godotmem import GodotMem
        m = GodotMem()
        s = Session(m)
        self.addCleanup(s.close)
        for v in (3632, 3302):
            m.put(v)
            m.churn()
            s.guided_step(v)
        self.assertTrue(s.guided.done)
        found = {c.addr for c in s.found()}          # dính thêm vài ô trùng hợp thì được
        self.assertLessEqual(set(m.at), found)
        self.assertLess(len(found), 6)
        it = s.keep("Vàng")
        for _ in range(5):                           # con trỏ tới nó đổi liên tục cũng không được mất dấu
            m.churn(200_000)
            s.set(it, 30000)
            self.assertEqual(m.values(), [30000] * 3)
            m.put(29710)
            self.assertEqual(s.show(it), 29710)


@unittest.skipUnless(WIN, "chỉ Windows")
class NativeTest(unittest.TestCase):
    def run_speed(self, bits):
        from viethoa.cheat.speed import Speed
        g = Game(bits)
        self.addCleanup(g.close)
        with mock.patch("viethoa.cheat.speed.base_dir", lambda: TMP):
            sp = Speed(g.mem())
            sp.set(5)
            read = lambda: [float(x) for x in g("gio").split()]
            a, t = read(), time.perf_counter()
            time.sleep(1)
            b, dt = read(), time.perf_counter() - t
            for x, y in zip(a, b):
                self.assertAlmostEqual((y - x) / dt, 5, delta=.3)
            Speed(g.mem()).set(1)                    # mở lại tool vẫn chỉnh tiếp được
            a, t = read(), time.perf_counter()
            time.sleep(.5)
            self.assertAlmostEqual((read()[0] - a[0]) / (time.perf_counter() - t), 1, delta=.1)
            self.assertGreaterEqual(a[0], b[0])      # đồng hồ không được chạy lùi

    def test_toc_do_64(self):
        self.run_speed(64)

    def test_toc_do_32(self):
        self.run_speed(32)

    def run_watch(self, bits):
        from viethoa.cheat.debug import Watch
        g = Game(bits)
        self.addCleanup(g.close)
        s = Session(g.mem())
        self.addCleanup(s.close)
        s.guided_step(80)
        g("danh", 13)
        s.guided_step(67)
        c = next(c for c in s.found() if c.kind == 1)
        w = Watch(s.mem, [c.addr], 20)
        self.assertTrue(w.ready.wait(10))
        g("danh", 2)
        g("danh", 2)
        time.sleep(.3)
        codes = [x for x, _ in w.result()]
        self.assertTrue(codes)
        self.assertEqual(g("danh", 1), "62.0")
        for x in codes:
            x.toggle()
        self.assertEqual(g("danh", 10), "62.0")      # tắt lệnh rồi thì không mất máu nữa
        for x in codes:
            x.toggle()
        self.assertEqual(g("danh", 10), "52.0")
        self.assertIn("game", codes[0].home[0])

    def test_lenh_ghi_64(self):
        self.run_watch(64)

    def test_lenh_ghi_32(self):
        self.run_watch(32)

    def test_tim_tien_trinh(self):
        from viethoa.cheat import winmem
        g = Game()
        self.addCleanup(g.close)
        self.assertEqual(winmem.find_process(TMP)[0], g.p.pid)
        with self.assertRaises(Locked):
            winmem.Process(g.p.pid, "cs2.exe", None)

    def test_registry(self):
        import winreg
        d = Path(tempfile.mkdtemp())
        (d / "X_Data").mkdir()
        (d / "X_Data/app.info").write_text("VietHoaThu\nGameThu")
        key = saves.prefs_key(d)
        saves.put_prefs(d, [["vang_h1", 5, 4], ["ten_h2", base64.b64encode(b"Bao\0").decode(), 3]])
        self.addCleanup(lambda: winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key))
        self.assertEqual(saves.prefs(d), [["vang_h1", 5, 4], ["ten_h2", base64.b64encode(b"Bao\0").decode(), 3]])


class SaveTest(unittest.TestCase):
    def test_chong_gian_lan(self):
        from viethoa.cheat import winmem
        d = Path(tempfile.mkdtemp())
        winmem.guard(d)
        (d / "EasyAntiCheat").mkdir()
        with self.assertRaises(Locked):
            winmem.guard(d)

    def test_dang_file(self):
        import struct
        fs = lambda s: struct.pack("<i", len(s) + 1) + s.encode() + b"\0"
        j = json.dumps({"party": {"_gold": 150, "items": [{"id": 1, "n": 2.5}]}, "s": "x: 5, 9"}).encode()
        lua = b'return {["dollars"]=4,["cards"]={[1]={["chips"]=10,},},name="a",hp=3.5}'
        gv = (b"GVAS" + b"\1\0\0\0" + fs("Money") + fs("IntProperty") + struct.pack("<iib", 4, 0, 0) + struct.pack("<i", 77)
              + fs("Hp") + fs("FloatProperty") + struct.pack("<iib", 0, 4, 0) + struct.pack("<f", 12.5) + fs("None"))
        sh = saves.SHELLS
        p = Path(tempfile.mkdtemp()) / "s"
        for name, data, first in (("json", j, "party._gold"), ("gzip", sh["gzip"][1](j), "party._gold"), ("balatro", sh["deflate"][1](lua), "dollars"),
                                  ("mv", lz.compress(j.decode()).encode(), "party._gold"), ("mz", sh["rpgmaker-mz"][1](j), "party._gold"),
                                  ("b64+gzip", base64.b64encode(sh["gzip"][1](j)), "party._gold"), ("unreal", gv, "Money"),
                                  ("ini", b"[a]\nmoney=50\nhp = 7.5\n", "money"), ("xml", b'<save><gold>12</gold><p hp="4"/></save>', "gold")):
            with self.subTest(name):
                p.write_bytes(data)
                before = saves.read(p)[2]
                self.assertEqual(before[0][0], first)
                saves.edit(p, {0: "999"})
                after = saves.read(p)[2]
                self.assertEqual([x[1] for x in after], ["999"] + [x[1] for x in before[1:]])
        with self.assertRaises(ToolError):
            saves.edit(p, {0: "abc"})
        p.write_bytes(os.urandom(500))
        with self.assertRaises(ToolError):
            saves.read(p)

    def test_sao_luu(self):
        d = Path(tempfile.mkdtemp())
        (d / "game/save").mkdir(parents=True)
        f = d / "game/save/a.json"
        f.write_text('{"gold": 5}')
        rs = saves.roots(d / "game")
        z = saves.backup(rs, d / "bk", note="thử")
        f.write_text('{"gold": 9}')
        self.assertEqual(saves.restore(z, rs, d / "bk"), 1)
        self.assertEqual(f.read_text(), '{"gold": 5}')
        self.assertEqual(len(saves.backups(d / "bk")), 2)


class LiveTest(unittest.TestCase):
    def test_go_chung(self):
        """Gắn cả Việt hoá lẫn UnityExplorer: gỡ cái nào cũng không làm hỏng cái kia, gỡ hết thì game sạch."""
        import struct
        core = {"winhttp.dll": b"x", "doorstop_config.ini": b"x", "BepInEx/core/BepInEx.dll": b"x"}
        kits = {"x64": core, "mono": {"BepInEx/plugins/XUnity.AutoTranslator/a.dll": b"a"},
                "ue-mono": {"plugins/sinai-dev-UnityExplorer/b.dll": b"b"}}
        for first in ("dich", "explorer"):
            r = Path(tempfile.mkdtemp())
            (r / "g/G_Data").mkdir(parents=True)
            (r / "g/G.exe").write_bytes(b"MZ" + bytes(58) + struct.pack("<I", 64) + b"PE\0\0" + struct.pack("<H", 0x8664))
            u = mock.Mock(root=r / "g", il2cpp=False, data=r / "g/G_Data")
            u.name = "Unity"
            made = {"dich": live.Live(u, r / "p/gan_vao_game.json"), "explorer": live.Live(u, r / "p/explorer.json", "explorer")}
            second = "explorer" if first == "dich" else "dich"
            with mock.patch.object(live, "fetch", lambda k, log: kits[k]):
                made[first].attach(lambda *_: None)
                made[second].attach(lambda *_: None)
            made[first].detach(lambda *_: None)
            self.assertFalse(made[first].attached)
            self.assertTrue(made[second].attached and (r / "g/winhttp.dll").exists())
            made[second].detach(lambda *_: None)
            self.assertEqual(sorted(p.name for p in (r / "g").rglob("*")), ["G.exe", "G_Data"])


class WebTest(unittest.TestCase):
    def test_doc_so(self):
        """Gõ y như game hiện. Từng có lỗi 3,632 bị hiểu thành 3 phẩy 632."""
        for t, v in {"3632": 3632, "3,632": 3632, "3.632": 3632, "1,234,567": 1234567, "1 234 567": 1234567, "30,000": 30000,
                     "12,5": 12.5, "0.75": .75, "0,632": .632, "1,234.5": 1234.5, "1.234,5": 1234.5, "-5": -5}.items():
            self.assertEqual(web.number(t), v, t)
        for t in ("", "3.6K", "abc", "1e9", "nan", "--1"):
            with self.assertRaises(ToolError):
                web.number(t)

    def test_chan_nguoi_la(self):
        app = web.App(tempfile.mkdtemp())
        srv, url = web.serve(app)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.addCleanup(app.quit.set)
        root, key = url.split("?k=")

        def ask(path, body=None, **h):
            r = urllib.request.Request(root + path, body, {"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in h.items()}})
            try:
                return urllib.request.urlopen(r).status
            except urllib.error.HTTPError as x:
                return x.code
        ok = {"Cookie": f"viethoa={key}"}
        self.assertEqual(ask(""), 403)
        self.assertEqual(ask("", **ok), 200)
        self.assertEqual(ask("api/games", b"{}", **ok), 200)
        self.assertEqual(ask("api/games", b"{}"), 403)
        self.assertEqual(ask("api/games", b"{}", Origin="http://xau.example", **ok), 403)
        self.assertEqual(ask("", Host="xau.example", **ok), 403)
        self.assertEqual(ask("../web.py", **ok), 404)


class LibraryTest(unittest.TestCase):
    def test_thu_muc_nhieu_game(self):
        d = Path(tempfile.mkdtemp())
        for n in ("Game A/a.exe", "Game B/bin/win64/b.exe", "Anh/x.png", "Bo cai/setup.exe"):
            (d / n).parent.mkdir(parents=True, exist_ok=True)
            (d / n).write_bytes(b"")
        with mock.patch.object(library.steam, "library", lambda: []):
            self.assertEqual([g["name"] for g in library.installed([d])], ["Game A", "Game B"])
            self.assertEqual([g["name"] for g in library.installed([d / "Game A"])], ["Game A"])

    @unittest.skipUnless(WIN, "chỉ Windows")
    def test_tim_goc(self):
        for exe, want in ((r"D:\S\steamapps\common\X\bin\x.exe", r"D:\S\steamapps\common\X"), (r"D:\Choi\Y\y.exe", r"D:\Choi\Y"),
                          (r"D:\Choi\Z\x64\z.exe", r"D:\Choi\Z")):
            self.assertEqual(str(library.game_root(exe)), want)
        self.assertIsInstance(library.running(), list)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
