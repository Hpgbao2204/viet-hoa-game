"""Gom game từ mọi nơi: đang chạy, Steam, Epic, GOG, và thư mục người dùng tự thêm."""
import json
import os
import re
import sys
from pathlib import Path

from . import steam

WIN = sys.platform == "win32"
SKIP = re.compile(r"unins|setup|install|crash|report|redist|launcher|updater|helper|dxweb|vcredist|dotnet|config", re.I)
# chương trình thường ngày, không phải game
APPS = {"explorer", "chrome", "msedge", "firefox", "brave", "opera", "coccoc", "browser", "steam", "steamwebhelper", "epicgameslauncher", "galaxyclient",
        "discord", "zalo", "telegram", "messenger", "slack", "teams", "ms-teams", "zoom", "spotify", "code", "cursor", "devenv", "idea64", "pycharm64",
        "python", "pythonw", "py", "cmd", "powershell", "pwsh", "windowsterminal", "conhost", "notepad", "notepad++", "winword", "excel", "powerpnt",
        "outlook", "onenote", "claude", "vlc", "obs64", "taskmgr", "photoshop", "figma", "notion", "viethoagame", "docker desktop", "githubdesktop",
        "textinputhost", "applicationframehost", "systemsettings", "nvidia app", "nvidia overlay", "nvcontainer", "lghub", "razer synapse", "unikeynt", "evkey64"}


def exes(folder):
    """Có file .exe nào giống game trong thư mục này không (nhìn sâu tối đa 3 tầng)."""
    for depth in ("*.exe", "*/*.exe", "*/*/*.exe", "*/*/*/*.exe"):
        try:
            if any(not SKIP.search(p.stem) for p in folder.glob(depth)):
                return True
        except OSError:
            pass
    return False


def game_root(exe):
    """Từ file .exe đang chạy lần ra thư mục gốc của game."""
    p = Path(exe).parent
    parts = [x.lower() for x in p.parts]
    if "common" in parts and "steamapps" in parts and len(p.parts) > parts.index("common") + 1:
        return Path(*p.parts[: parts.index("common") + 2])
    if "binaries" in parts:                          # Unreal: Game/Ten/Binaries/Win64/x.exe
        i = parts.index("binaries")
        up = Path(*p.parts[: max(i - 1, 1)])
        return up if i > 2 and (Path(*p.parts[:i]) / "Content").is_dir() else Path(*p.parts[:i])
    while p.name.lower() in ("bin", "x64", "win64", "x86", "win32", "windows", "game", "bin64") and len(p.parts) > 2:
        p = p.parent
    return p


def epic():
    root = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Epic/EpicGamesLauncher/Data/Manifests"
    for f in root.glob("*.item"):
        try:
            d = json.loads(f.read_text("utf-8", "ignore"))
            yield d["DisplayName"], d["InstallLocation"]
        except (OSError, ValueError, KeyError):
            pass


def gog():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\GOG.com\Games") as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                with winreg.OpenKey(k, winreg.EnumKey(k, i)) as g:
                    try:
                        yield winreg.QueryValueEx(g, "gameName")[0], winreg.QueryValueEx(g, "path")[0]
                    except OSError:
                        pass
    except (ImportError, OSError):
        pass


def installed(added=()):
    """[{name, path, appid, from}] mọi game đã cài. added: thư mục tự thêm, có thể là một game hoặc cả kho."""
    out, seen = [], set()

    def add(name, path, src, appid=None):
        key = os.path.normcase(os.path.abspath(path))
        if key not in seen and Path(path).is_dir():
            seen.add(key)
            out.append({"name": name, "path": str(path), "appid": appid, "from": src})

    for n, p, i in steam.library():
        add(n, p, "Steam", i)
    for n, p in epic():
        add(n, p, "Epic", None)
    for n, p in gog():
        add(n, p, "GOG", None)
    for a in added:
        a = Path(a)
        if not a.is_dir():
            continue
        try:
            subs = [d for d in sorted(a.iterdir()) if d.is_dir() and not d.name.startswith((".", "_", "$"))]
            one = any(not SKIP.search(p.stem) for p in a.glob("*.exe"))
            kids = [] if one else [d for d in subs if exes(d)]
        except OSError:
            continue
        if len(kids) > 1:
            for d in kids:
                add(d.name, d, a.name or str(a))
        else:
            add(a.name, a, "Tự thêm")
    return sorted(out, key=lambda g: g["name"].lower())


def running():
    """[{name, path, pid}] chương trình đang mở cửa sổ mà có thể là game, cái ăn RAM nhiều đứng trước."""
    if not WIN:
        return []
    import ctypes as C
    from ctypes import wintypes as W

    from .cheat import winmem
    u, found = C.WinDLL("user32"), {}
    proto = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    u.GetWindowThreadProcessId.argtypes = [W.HWND, C.POINTER(W.DWORD)]
    u.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, C.c_int]
    u.IsWindowVisible.argtypes = [W.HWND]
    u.EnumWindows.argtypes = [proto, W.LPARAM]

    def each(h, _):
        if u.IsWindowVisible(h):
            t, pid = C.create_unicode_buffer(200), W.DWORD()
            if u.GetWindowTextW(h, t, 200):
                u.GetWindowThreadProcessId(h, C.byref(pid))
                found.setdefault(pid.value, t.value.strip())
        return True

    u.EnumWindows(proto(each), 0)
    win, out = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows")), []
    for pid, title in found.items():
        exe = winmem.exe_path(pid)
        if not exe or pid == os.getpid() or os.path.normcase(exe).startswith(win) or "\\windowsapps\\microsoft" in exe.lower():
            continue
        if Path(exe).stem.lower() in APPS or not title:
            continue
        out.append((winmem.private_mb(pid), {"name": title, "path": str(game_root(exe)), "pid": pid, "exe": Path(exe).name}))
    return [g for _, g in sorted(out, key=lambda x: -x[0])]
