"""Phần sau của giao diện: máy chủ nhỏ chỉ nghe trên chính máy này, cửa sổ thì nhờ Edge hoặc Chrome vẽ."""
import ctypes
import json
import mimetypes
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import actions, library
from .core import Locked, Project, ToolError, base_dir
from .engines import find_engine
from .live import Live, active

UI = Path(__file__).parent / "ui"
WIN = sys.platform == "win32"


def number(text):
    """Đọc số đúng như game hiện: 3,632 hay 3.632 hay 1 234 567 đều là hàng nghìn. Còn 12,5 với 0.75 là số lẻ."""
    t = re.sub(r"[\s_'\u2019]", "", str(text))
    if re.fullmatch(r"[+-]?[1-9]\d{0,2}(,\d{3})+(\.\d+)?", t):
        t = t.replace(",", "")
    elif re.fullmatch(r"[+-]?[1-9]\d{0,2}(\.\d{3})+(,\d+)?", t):
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", ".")
    if not re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)", t):
        raise ToolError("Nhập số thôi nhé. Game viết tắt kiểu 3.6K thì tìm chỗ nào hiện đủ số.")
    return float(t)


class App:
    """Trạng thái của tool. Mọi hàm api_* gọi được từ giao diện."""

    def __init__(self, home=None):
        self.home = Path(home or base_dir() / "projects")
        self.lock = threading.RLock()
        self.game = self.session = self.speed = self.watch = self.hot = None
        self.blocked = self.running = self.task = self.task_err = None
        self.codes, self.logs, self.toast, self.rows, self.mode = [], [], None, [], "so"
        self.viewers, self.seen, self.quit = 0, time.time(), threading.Event()
        self.saves = {"roots": [], "files": [], "open": None}
        self.tick = threading.Event()
        threading.Thread(target=self.watcher, daemon=True).start()

    # ---- tiện ích ----
    def say(self, text, bad=False):
        self.toast = {"id": secrets.token_hex(4), "text": str(text), "bad": bad}
        self.tick.set()

    def log(self, text=""):
        self.logs = (self.logs + [str(text)])[-400:]
        self.tick.set()

    def progress(self, f):
        if self.task:
            self.task["progress"] = round(float(f), 3)

    def run(self, name, fn):
        """Việc lâu thì chạy riêng, mỗi lúc một việc."""
        with self.lock:
            if self.task:
                raise ToolError("Đang bận: " + self.task["name"])
            self.task = {"name": name, "progress": 0}

        def work():
            try:
                fn()
            except Locked as x:
                self.log(f"GAME BỊ KHOÁ: {x}")
                self.say(x, True)
            except ToolError as x:
                self.log(f"Lỗi: {x}")
                self.say(x, True)
            except PermissionError as x:
                self.say(f"Không ghi được {x.filename or ''}. Thoát game rồi thử lại.", True)
            except Exception as x:
                self.log(traceback.format_exc())
                self.say(f"Lỗi lạ: {x}. Chi tiết nằm trong nhật ký ở thẻ Việt hoá.", True)
            finally:
                self.task = None
                self.tick.set()

        threading.Thread(target=work, daemon=True).start()

    def need(self):
        if not self.game:
            raise ToolError("Chọn game trước đã.")
        return self.game["path"]

    def need_session(self):
        if not self.session:
            raise ToolError(self.blocked or "Mở game lên trước đã.")
        return self.session

    def item(self, n):
        s = self.need_session()
        if not 0 <= n < len(s.items):
            raise ToolError("Ô này đang trống.")
        return s.items[n]

    def project(self):
        return Project(self.need(), self.home)

    # ---- theo dõi game bật tắt ----
    def watcher(self):
        from .cheat import winmem
        while not self.quit.is_set():
            try:
                g = self.game
                run = None
                if g and g.get("pid"):               # chọn thẳng từ danh sách đang chạy
                    exe = winmem.exe_path(g["pid"])
                    run = (g["pid"], os.path.basename(exe)) if exe else None
                if g and not run:
                    g["pid"] = None
                    run = winmem.find_process(g["path"])
                with self.lock:
                    if g is self.game:
                        if self.session and (not run or run[0] != self.session.mem.pid or not self.session.mem.alive()):
                            self.drop()
                        if run != self.running:
                            self.running, self.blocked = run, None
                        if run and not self.session and not self.blocked and not self.task:
                            self.attach(run)
            except Exception as x:
                self.blocked = str(x)
            if self.viewers:
                self.seen = time.time()
            elif time.time() - self.seen > 20:       # cửa sổ đóng rồi thì nghỉ
                self.quit.set()
            self.quit.wait(1.5)
        with self.lock:
            self.drop()

    def drop(self):
        s, self.session, self.speed, self.watch, self.codes, self.rows = self.session, None, None, None, [], []
        if s:
            s.close()

    def attach(self, run):
        from .cheat.hotkeys import Hotkeys
        from .cheat.session import Session
        from .cheat.speed import Speed
        from .cheat.winmem import Process
        try:
            p = Process(run[0], run[1], self.game["path"])
        except (Locked, ToolError) as x:
            self.blocked = str(x)
            return
        s = Session(p, self.game["path"], self.project().dir / "cheat.json")
        self.session, self.speed = s, Speed(p)
        self.speed.open()
        self.hot = self.hot or Hotkeys(self.hotkey)
        if s.store.exists():
            def load():
                s.load(self.progress)
                ok = [i.name for i in s.items if not i.lost]
                if s.items:
                    self.say("Tìm lại được: " + ", ".join(ok) if ok else "Chưa thấy lại số nào. Vào hẳn màn chơi rồi bấm Tìm lại.")
            self.run("Tìm lại các số đã lưu", load)

    def hotkey(self, what, n):
        s = self.session
        if not s:
            return None
        if what in ("cham", "nhanh", "thuong"):
            self.api_speed({"cham": self.speed.now / 1.5, "nhanh": self.speed.now * 1.5, "thuong": 1}[what])
            return True
        if n >= len(s.items):
            return None
        it = s.items[n]
        if what == "cong":
            s.add(it, it.step or 100)
        else:
            s.set_lock(it, None if it.lock else "giu")
        self.tick.set()
        return True

    # ---- ảnh chụp trạng thái cho giao diện ----
    def state(self):
        s, out = self.session, []
        if s:
            for it in list(s.items):
                v = s.show(it)
                it.shown = v if v is not None else getattr(it, "shown", None)
                out.append({"name": it.name, "value": None if it.lost else it.shown, "lost": it.lost, "lock": it.lock, "target": it.target,
                            "step": it.step or 100, "copies": len(it.copies), "undo": it.undo})
        f = {"mode": self.mode, "steps": [], "count": None, "done": False, "rows": self.rows}
        if s and s.guided:
            f.update(steps=s.guided.values, count=len(s.guided.hits) if s.guided.hits is not None else None, done=s.guided.done)
        elif s and s.unknown:
            f.update(steps=[""] * s.unknown.steps, count=len(s.unknown.hits) if s.unknown.hits is not None else None, done=s.unknown.done)
        w = self.watch
        return {"game": self.game and {k: v for k, v in self.game.items() if k != "pid"}, "running": self.running and self.running[1], "ready": bool(s), "blocked": self.blocked, "task": self.task,
                "find": f, "items": out, "speed": self.speed.now if self.speed else 1.0, "watching": bool(w), "hits": sum(w.hits.values()) if w else 0,
                "codes": [{"text": c.text, "count": n, "home": c.home and f"{c.home[0]}+{c.home[1]:X}", "off": c.off} for c, n in self.codes],
                "log": self.logs[-120:], "toast": self.toast, "saves": self.saves}

    # ---- chọn game ----
    def added(self):
        p = self.home / "them_tay.json"
        return json.loads(p.read_text("utf-8")) if p.exists() else []

    def api_games(self):
        return {"running": library.running(), "installed": library.installed(self.added())}

    def api_open(self, path, name=None, appid=None, pid=None):
        if not Path(path).is_dir():
            raise ToolError("Không thấy thư mục game này nữa.")
        with self.lock:
            if self.task:
                raise ToolError("Đang bận: " + self.task["name"])
            self.drop()
            e = lock = kind = None
            try:            # không đọc được file thì chỉ mất phần Việt hoá, cheat với save vẫn chạy
                e = find_engine(Path(path))
                kind = e.name if e else None
            except Locked as x:
                lock, kind = str(x), x.engine
            except Exception as x:
                lock = f"Không đọc được file của game này ({x})."
            self.game = {"path": path, "name": name or Path(path).name, "appid": appid, "pid": pid,
                         "engine": kind, "locked": lock, "unity": bool(e and e.id == "unity")}
            self.running = self.blocked = None
            self.logs, self.saves = [], {"roots": [], "files": [], "open": None}
            self.explorer_state()

    def explorer_state(self):
        if self.game["unity"]:
            self.game["explorer"] = active(self.project().dir / "explorer.json")

    def api_pick(self):
        """Mở hộp chọn thư mục của Windows. Chạy ở tiến trình riêng vì tkinter đòi luồng chính."""
        cmd = [sys.executable, "--chon-thu-muc"] if getattr(sys, "frozen", False) else [sys.executable.replace("pythonw", "python"), "-m", "viethoa", "--chon-thu-muc"]
        r = subprocess.run(cmd, capture_output=True, cwd=base_dir(), creationflags=0x08000000 if WIN else 0)
        p = r.stdout.decode("utf-8", "replace").strip()
        if not p:
            return None
        p = str(Path(p))
        if p not in self.added():
            self.home.mkdir(parents=True, exist_ok=True)
            (self.home / "them_tay.json").write_text(json.dumps(self.added() + [p], ensure_ascii=False), "utf-8")
        return p

    def api_play(self):
        g = self.game or {}
        if not g.get("appid") or not WIN:
            raise ToolError("Game này không mở qua Steam được, mày tự mở nhé.")
        os.startfile(f"steam://rungameid/{int(g['appid'])}")

    # ---- dò số ----
    def fill(self):
        s = self.session
        self.rows = [{"value": c.get(s.mem), "kind": c.kind, "moved": not c.still, "sure": c.strength(s.sc.rarity) >= 24} for c in s.found()]

    def api_find(self, value):
        s = self.need_session()
        v = number(value)
        self.mode = "so"

        def go():
            self.rows = []
            s.guided_step(v, self.progress)
            self.fill()
        self.run("Đang quét RAM", go)

    def api_change(self, what, value=None):
        s = self.need_session()
        self.mode = "tanggiam"

        def go():
            self.rows = []
            s.unknown_step(what, value, self.progress)
            if what == "chup" and s.unknown.skipped:
                self.say(f"Game ăn nhiều RAM, bỏ qua {s.unknown.skipped >> 20} MB vùng nhớ lớn nhất.")
            self.fill()
        self.run("Đang chụp RAM" if what == "chup" else "Đang so hai lần chụp", go)

    def api_reset(self, mode=None):
        self.need_session().reset()
        self.rows, self.mode = [], mode or self.mode

    def api_keep(self, name, picks):
        s = self.need_session()
        it = s.keep(name.strip()[:24] or f"Số {len(s.items) + 1}", picks)
        self.rows = []
        return s.items.index(it)

    def api_fix(self, name, picks, value):
        """Giữ các ô vừa tìm và sửa luôn."""
        v = number(value)
        if abs(v) > 2_000_000_000:
            raise ToolError("Số lớn quá, game dễ bị tràn số. Thử dưới 2 tỷ.")
        self.api_set(self.api_keep(name, picks), v)

    # ---- sửa số ----
    def api_set(self, n, value):
        it, s = self.item(n), self.session
        v = number(value)
        if abs(v) > 2_000_000_000:
            raise ToolError("Số lớn quá, game dễ bị tràn số. Thử dưới 2 tỷ.")
        self.run("Đang sửa", lambda: (s.set(it, v, self.progress), self.say(f"Đã sửa {it.name} thành {v:.10g}. Số trên màn hình chưa nhảy thì mua, bán hoặc chuyển trang cho game vẽ lại.")))

    def api_add(self, n):
        it, s = self.item(n), self.session
        self.run("Đang cộng", lambda: s.add(it, it.step or 100))

    def api_step(self, n, value):
        self.item(n).step = number(value)
        self.session.save()

    def api_lock(self, n, mode):
        self.session.set_lock(self.item(n), mode if mode in ("giu", "khong_giam") else None)

    def api_undo(self, n):
        self.session.undo(self.item(n))

    def api_again(self, n, value=None):
        it, s = self.item(n), self.session
        v = number(value) if value not in (None, "") else None

        def go():
            if v is None:
                s.seek(it, self.progress)
                if it.lost:
                    raise ToolError("Chưa thấy. Nhập số đang hiện trong game rồi bấm Tìm lại.")
            else:
                s.again(it, v, self.progress)
            self.say(f"Tìm lại được {it.name}.")
        self.run("Đang tìm lại " + it.name, go)

    def api_forget(self, n):
        self.session.remove(self.item(n))

    def api_speed(self, x):
        self.need_session()
        self.speed.set(x)

    # ---- tìm lệnh ghi ----
    def api_watch(self, n):
        from .cheat.debug import Watch
        it = self.item(n)
        if self.watch:
            raise ToolError("Đang theo dõi rồi.")
        for c in it.copies:
            c.intact(self.session.sc)
        self.watch = Watch(self.session.mem, [c.addr for c in it.copies if not c.lost], 60)

    def api_watch_stop(self):
        w, self.watch = self.watch, None
        if not w:
            return
        for c, _ in self.codes:
            if c.off:
                c.toggle()
        self.codes = w.result()
        if not self.codes:
            raise ToolError("Chưa bắt được lệnh nào. Bấm Theo dõi rồi vào game làm cho số đổi.")

    def api_code(self, i):
        self.codes[i][0].toggle()

    # ---- UnityExplorer ----
    def api_explorer(self, on):
        g = self.need()
        if self.running:
            raise ToolError("Thoát game trước đã.")

        def go():
            e = find_engine(Path(g))
            if not e or e.id != "unity":
                raise ToolError("UnityExplorer chỉ dùng cho game Unity.")
            lv = Live(e, self.project().dir / "explorer.json", "explorer")
            lv.attach(self.log) if on else lv.detach(self.log)
            self.explorer_state()
            self.say("Đã gắn. Mở game, bấm F7 để hiện bảng (lần đầu mở hơi lâu)." if on else "Đã gỡ UnityExplorer.")
        self.run("Đang gắn UnityExplorer" if on else "Đang gỡ UnityExplorer", go)

    # ---- save ----
    def save_roots(self):
        from .cheat import saves
        return saves.roots(self.need(), self.game["appid"], self.game["name"])

    def save_dir(self):
        return self.project().dir / "sao_luu"

    def api_saves(self):
        from .cheat import saves

        def go():
            rs = self.save_roots()
            self.saves = {"roots": [{"label": a, "path": str(b)} for a, b in rs],
                          "files": [{"root": n, "rel": r, "size": s, "time": t} for n, r, s, t in saves.files(rs)],
                          "prefs": len(saves.prefs(self.need())), "backups": saves.backups(self.save_dir()), "open": None}
        self.run("Đang tìm save", go)

    def api_backup(self, note=""):
        from .cheat import saves

        def go():
            p = saves.backup(self.save_roots(), self.save_dir(), self.need(), note[:60])
            self.saves = {**self.saves, "backups": saves.backups(self.save_dir())}
            self.say(f"Đã sao lưu vào {p.name}")
        self.run("Đang sao lưu", go)

    def api_restore(self, file):
        from .cheat import saves
        if self.running:
            raise ToolError("Thoát game trước, không thì game ghi đè lại save.")
        if file not in {b["file"] for b in saves.backups(self.save_dir())}:
            raise ToolError("Không thấy bản sao lưu này.")

        def go():
            n = saves.restore(self.save_dir() / file, self.save_roots(), self.save_dir(), self.need())
            self.saves = {**self.saves, "backups": saves.backups(self.save_dir()), "open": None}
            self.say(f"Đã trả lại {n} file save. Save lúc nãy cũng được cất thành một bản riêng.")
        self.run("Đang trả save về", go)

    def save_path(self, root, rel):
        rs = self.save_roots()
        if not 0 <= root < len(rs):
            raise ToolError("Bấm Tìm lại save.")
        p = (rs[root][1] / rel).resolve()
        if rs[root][1].resolve() not in p.parents or not p.is_file():
            raise ToolError("Không thấy file này nữa.")
        return p

    def api_read(self, root, rel, q=""):
        from .cheat import saves
        _, shells, rows = saves.read(self.save_path(root, rel))
        q = q.lower().strip()
        hit = [(i, r[0], r[1]) for i, r in enumerate(rows) if not q or q in r[0].lower() or q == r[1]]
        return {"shells": shells, "total": len(rows), "match": len(hit), "rows": hit[:200]}

    def api_write(self, root, rel, changes):
        from .cheat import saves
        if self.running:
            raise ToolError("Thoát game trước, không thì game ghi đè lại save.")
        p = self.save_path(root, rel)

        def go():
            saves.backup(self.save_roots(), self.save_dir(), self.need(), f"trước khi sửa {p.name}")
            n = saves.edit(p, {int(k): v for k, v in changes.items()})
            self.saves = {**self.saves, "backups": saves.backups(self.save_dir())}
            self.say(f"Đã sửa {n} chỗ trong {p.name}. Bản cũ nằm trong danh sách sao lưu.")
        self.run("Đang sửa save", go)

    # ---- Việt hoá ----
    def api_vh(self, what, live=False, fonts=True):
        path = self.need()
        log, kw = self.log, {"home": self.home}
        if what == "thu_muc":
            d = self.project().done
            d.mkdir(parents=True, exist_ok=True)
            return self.reveal(d)
        name, fn = {
            "quet": ("Quét chữ và font", lambda: actions.scan(path, log, live=live, **kw)),
            "xuat": ("Xuất chữ", lambda: (p := actions.export(path, log=log, live=live, **kw)) and self.reveal(p.todo)),
            "kiemtra": ("Kiểm tra bản dịch", lambda: actions.verify(path, log, **kw)),
            "cai": ("Cài vào game", lambda: actions.install(path, None, fonts, log, live=live, **kw)),
            "go": ("Gỡ khỏi game", lambda: actions.uninstall(path, log, **kw)),
        }[what]
        self.log(f"--- {name} ---")
        self.run(name, fn)

    def reveal(self, folder):
        if WIN:
            os.startfile(folder)


def make_handler(app, token):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def send(self, code, body=b"", kind="text/plain; charset=utf-8", **extra):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
            for k, v in extra.items():
                self.send_header(k.replace("_", "-"), v)
            self.end_headers()
            self.wfile.write(body)

        def allowed(self):
            """Trang web lạ mở trong trình duyệt không được phép ra lệnh cho tool."""
            host = self.headers.get("Host", "")
            org = self.headers.get("Origin")
            me = f"127.0.0.1:{self.server.server_address[1]}"
            got = {c.strip() for c in self.headers.get("Cookie", "").split(";")}
            return host == me and org in (None, f"http://{me}") and any(secrets.compare_digest(c, f"viethoa={token}") for c in got)

        def do_GET(self):
            path, _, q = self.path.partition("?")
            if path == "/" and secrets.compare_digest(q, "k=" + token):
                return self.send(303, Location="/", Set_Cookie=f"viethoa={token}; HttpOnly; SameSite=Strict; Path=/")
            if not self.allowed():
                return self.send(403, "Mở tool bằng run.bat nhé.".encode())
            if path == "/su-kien":
                return self.events()
            p = (UI / (path.lstrip("/") or "index.html")).resolve()
            p = p if UI.resolve() in p.parents and p.is_file() else None
            if not p:
                return self.send(404)
            kind = {".js": "text/javascript; charset=utf-8", ".woff2": "font/woff2", ".css": "text/css; charset=utf-8",
                    ".html": "text/html; charset=utf-8"}.get(p.suffix) or mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            self.send(200, p.read_bytes(), kind, Cache_Control="no-cache")

        def events(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.close_connection = True
            app.viewers += 1
            last, beat = None, 0
            try:
                while not app.quit.is_set():
                    now = json.dumps(app.state(), ensure_ascii=False, default=float)
                    if now != last or time.time() - beat > 5:
                        self.wfile.write(f"data: {now}\n\n".encode())
                        self.wfile.flush()
                        last, beat = now, time.time()
                    app.tick.wait(0.15 if app.task else 0.4)
                    app.tick.clear()
            except OSError:
                pass
            finally:
                app.viewers -= 1

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(n, 4 << 20))
            if not self.allowed() or self.headers.get("Content-Type") != "application/json":
                return self.send(403)
            fn = getattr(app, "api_" + self.path.removeprefix("/api/"), None)
            if not fn:
                return self.send(404)
            try:
                out = {"ok": fn(**json.loads(raw or b"{}"))}
            except (ToolError, Locked) as x:
                out = {"loi": str(x)}
            except Exception as x:
                app.log(traceback.format_exc())
                out = {"loi": f"Lỗi lạ: {x}"}
            app.tick.set()
            self.send(200, json.dumps(out, ensure_ascii=False, default=float).encode(), "application/json")

    return Handler


def browser():
    if not WIN:
        return None
    for root in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        for sub in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            p = Path(os.environ.get(root, "?")) / sub
            if p.is_file():
                return p
    return None


def open_window(url):
    exe = browser()
    if not exe:
        return webbrowser.open(url)
    u = ctypes.WinDLL("user32")
    w, h = u.GetSystemMetrics(0), u.GetSystemMetrics(1)      # đã trừ mức phóng to của Windows, đúng đơn vị Edge cần
    a, b = int(w * .84), int(h * .86)
    subprocess.Popen([str(exe), f"--app={url}", f"--user-data-dir={base_dir() / 'tai-ve' / 'cua-so'}", f"--window-size={a},{b}",
                      f"--window-position={(w - a) // 2},{(h - b) // 3}", "--no-first-run", "--no-default-browser-check"])


def pick_folder():
    import tkinter as tk
    from tkinter import filedialog
    r = tk.Tk()
    r.withdraw()
    r.attributes("-topmost", True)
    p = filedialog.askdirectory(parent=r, title="Chọn thư mục game")
    sys.stdout.buffer.write((p or "").encode())
    return 0


def serve(app, port=0):
    token = secrets.token_urlsafe(24)
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app, token))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/?k={token}"


def main(argv=()):
    if "--chon-thu-muc" in argv:
        return pick_folder()
    for n in ("stdout", "stderr"):                   # chạy bằng pythonw thì không có màn hình đen để in
        if getattr(sys, n) is None:
            setattr(sys, n, open(os.devnull, "w", encoding="utf-8"))
    app = App()
    srv, url = serve(app)
    if "--khong-mo" in argv:
        print(url, flush=True)
    else:
        open_window(url)
    try:
        while not app.quit.wait(1):
            pass
    except KeyboardInterrupt:
        app.quit.set()
    time.sleep(.3)
    with app.lock:
        app.drop()
    srv.shutdown()
    return 0
