"""Đọc ghi RAM của game trên Windows."""
import ctypes as C
import os
import struct
import sys
from ctypes import wintypes as W
from pathlib import Path

from ..core import Locked, ToolError

WIN = sys.platform == "win32"
ANTICHEAT = ("easyanticheat", "eac_launcher", "battleye", "beclient", "beservice", "vgk.sys", "vanguard", "xigncode",
             "gameguard", "nprotect", "faceit", "eaanticheat", "anticheatexpert", "ricochet", "punkbuster")
ONLINE = {"cs2.exe", "csgo.exe", "dota2.exe", "tf_win64.exe", "hl2.exe", "valorant-win64-shipping.exe", "league of legends.exe",
          "overwatch.exe", "r5apex.exe", "fortniteclient-win64-shipping.exe", "rainbowsix.exe", "genshinimpact.exe",
          "starrail.exe", "robloxplayerbeta.exe", "pubg.exe", "tslgame.exe", "destiny2.exe", "warframe.x64.exe",
          "pathofexile.exe", "pathofexilesteam.exe", "deadlock.exe", "gta5.exe", "wow.exe"}
WRITABLE = 0x04 | 0x08 | 0x40 | 0x80


class MBI(C.Structure):
    _fields_ = [("base", C.c_uint64), ("alloc", C.c_uint64), ("aprot", W.DWORD), ("pad", W.DWORD),
                ("size", C.c_uint64), ("state", W.DWORD), ("prot", W.DWORD), ("type", W.DWORD), ("pad2", W.DWORD)]


class PE32(C.Structure):
    _fields_ = [("size", W.DWORD), ("usage", W.DWORD), ("pid", W.DWORD), ("heap", C.c_size_t), ("mod", W.DWORD),
                ("threads", W.DWORD), ("ppid", W.DWORD), ("pri", C.c_long), ("flags", W.DWORD), ("exe", W.WCHAR * 260)]


if WIN:
    k32 = C.WinDLL("kernel32", use_last_error=True)
    psapi = C.WinDLL("psapi", use_last_error=True)
    H, P, SZ = W.HANDLE, C.c_void_p, C.c_size_t
    for lib, name, res, args in (
        (k32, "OpenProcess", H, [W.DWORD, W.BOOL, W.DWORD]),
        (k32, "CloseHandle", W.BOOL, [H]),
        (k32, "ReadProcessMemory", W.BOOL, [H, P, P, SZ, C.POINTER(SZ)]),
        (k32, "WriteProcessMemory", W.BOOL, [H, P, P, SZ, C.POINTER(SZ)]),
        (k32, "VirtualQueryEx", SZ, [H, P, P, SZ]),
        (k32, "VirtualProtectEx", W.BOOL, [H, P, SZ, W.DWORD, C.POINTER(W.DWORD)]),
        (k32, "FlushInstructionCache", W.BOOL, [H, P, SZ]),
        (k32, "VirtualAllocEx", P, [H, P, SZ, W.DWORD, W.DWORD]),
        (k32, "VirtualFreeEx", W.BOOL, [H, P, SZ, W.DWORD]),
        (k32, "CreateRemoteThread", H, [H, P, SZ, P, P, W.DWORD, P]),
        (k32, "WaitForSingleObject", W.DWORD, [H, W.DWORD]),
        (k32, "GetExitCodeProcess", W.BOOL, [H, C.POINTER(W.DWORD)]),
        (k32, "IsWow64Process", W.BOOL, [H, C.POINTER(W.BOOL)]),
        (k32, "QueryFullProcessImageNameW", W.BOOL, [H, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD)]),
        (k32, "CreateToolhelp32Snapshot", H, [W.DWORD, W.DWORD]),
        (k32, "Process32FirstW", W.BOOL, [H, C.POINTER(PE32)]),
        (k32, "Process32NextW", W.BOOL, [H, C.POINTER(PE32)]),
        (psapi, "EnumProcessModulesEx", W.BOOL, [H, C.POINTER(C.c_void_p), W.DWORD, C.POINTER(W.DWORD), W.DWORD]),
        (psapi, "GetModuleFileNameExW", W.DWORD, [H, P, W.LPWSTR, W.DWORD]),
        (psapi, "GetModuleInformation", W.BOOL, [H, P, P, W.DWORD]),
    ):
        f = getattr(lib, name)
        f.restype, f.argtypes = res, args


def exe_path(pid):
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    try:
        b, n = C.create_unicode_buffer(32768), W.DWORD(32768)
        return b.value if k32.QueryFullProcessImageNameW(h, 0, b, C.byref(n)) else None
    finally:
        k32.CloseHandle(h)


def processes():
    """[(pid, tên exe)]"""
    if not WIN:
        return []
    s, e, out = k32.CreateToolhelp32Snapshot(2, 0), PE32(), []
    e.size = C.sizeof(e)
    ok = k32.Process32FirstW(s, C.byref(e))
    while ok:
        out.append((e.pid, e.exe))
        ok = k32.Process32NextW(s, C.byref(e))
    k32.CloseHandle(s)
    return out


def private_mb(pid):
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return 0
    class PMC(C.Structure):
        _fields_ = [("cb", W.DWORD), ("pf", W.DWORD)] + [(f"f{i}", C.c_size_t) for i in range(8)]
    m = PMC(cb=C.sizeof(PMC))
    fn = k32.K32GetProcessMemoryInfo
    fn.argtypes, fn.restype = [W.HANDLE, C.c_void_p, W.DWORD], W.BOOL
    fn(h, C.byref(m), m.cb)
    k32.CloseHandle(h)
    return m.f1 >> 20


def find_process(folder):
    """Tiến trình đang chạy từ thư mục game. Có nhiều thì lấy cái ăn RAM nhất (Unreal có exe mồi)."""
    if not WIN:
        return None
    root, best = os.path.normcase(os.path.abspath(folder)).rstrip("\\") + "\\", None
    for pid, exe in processes():
        if pid < 8:
            continue
        p = exe_path(pid)
        if p and os.path.normcase(p).startswith(root) and not exe.lower().startswith(("unitycrashhandler", "crashreport")):
            r = (private_mb(pid), pid, exe)
            best = max(best, r) if best else r
    return best and (best[1], best[2])


def guard(folder, exe=""):
    """Không đụng vào game online hoặc có chống gian lận."""
    if exe.lower() in ONLINE:
        raise Locked(f"{exe} là game online. Tool chỉ dùng cho game chơi một mình.")
    if folder:
        base = Path(folder)
        for depth in ("*", "*/*", "*/*/*", "*/*/*/*"):
            for p in base.glob(depth):
                n = p.name.lower()
                if any(a in n for a in ANTICHEAT) and not n.endswith((".txt", ".md", ".html")):
                    raise Locked(f"Game có chống gian lận ({p.name}). Cheat dễ bị khoá tài khoản nên tool không mở.")


class Process:
    """Một game đang chạy."""

    def __init__(self, pid, exe="", folder=None):
        if not WIN:
            raise ToolError("Phần cheat chỉ chạy trên Windows.")
        guard(folder, exe)
        self.pid, self.exe, self.folder = pid, exe, folder
        self.h = k32.OpenProcess(0x043A, False, pid)     # đọc, ghi, cấp vùng nhớ, tạo luồng, hỏi thông tin
        if not self.h:
            e = C.get_last_error()
            raise ToolError("Windows không cho đụng vào game. Game đang chạy quyền Admin thì chạy tool bằng quyền Admin luôn."
                            if e == 5 else f"Không mở được game (lỗi {e}).")
        w = W.BOOL()
        k32.IsWow64Process(self.h, C.byref(w))
        self.bits = 32 if w.value or struct.calcsize("P") == 4 else 64
        for m in self.modules():
            if any(a in m[2].lower() for a in ANTICHEAT):
                self.close()
                raise Locked(f"Game đang chạy chống gian lận ({m[2]}). Tool dừng ở đây.")

    def close(self):
        if self.h:
            k32.CloseHandle(self.h)
            self.h = None

    def alive(self):
        c = W.DWORD()
        return bool(self.h) and bool(k32.GetExitCodeProcess(self.h, C.byref(c))) and c.value == 259

    def regions(self, image=False):
        """Vùng nhớ ghi được. image=True thì chỉ lấy vùng của file exe/dll."""
        a, m, out = 0, MBI(), []
        top = 0x7FFFFFFF0000 if self.bits == 64 else 0xFFFF0000
        while a < top and k32.VirtualQueryEx(self.h, C.c_void_p(a), C.byref(m), C.sizeof(m)):
            if m.state == 0x1000 and m.prot & WRITABLE and not m.prot & 0x700:   # bỏ GUARD, NOCACHE, WRITECOMBINE
                if not image or m.type == 0x1000000:
                    out.append((m.base, m.size))
            a = m.base + m.size
        return out

    def read(self, addr, n):
        b, got = C.create_string_buffer(n), C.c_size_t()
        k32.ReadProcessMemory(self.h, C.c_void_p(addr), b, n, C.byref(got))
        return b.raw[:got.value] if got.value else b""

    def read_into(self, addr, buf, n):
        got = C.c_size_t()
        k32.ReadProcessMemory(self.h, C.c_void_p(addr), buf, n, C.byref(got))
        return got.value

    def write(self, addr, data, code=False):
        got, old = C.c_size_t(), W.DWORD()
        if code:
            k32.VirtualProtectEx(self.h, C.c_void_p(addr), len(data), 0x40, C.byref(old))
        ok = k32.WriteProcessMemory(self.h, C.c_void_p(addr), data, len(data), C.byref(got))
        if code:
            k32.VirtualProtectEx(self.h, C.c_void_p(addr), len(data), old.value, C.byref(W.DWORD()))
            k32.FlushInstructionCache(self.h, C.c_void_p(addr), len(data))
        return bool(ok) and got.value == len(data)

    def modules(self):
        """[(địa chỉ, cỡ, đường dẫn)]"""
        arr, need = (C.c_void_p * 2048)(), W.DWORD()
        if not psapi.EnumProcessModulesEx(self.h, arr, C.sizeof(arr), C.byref(need), 1 if self.bits == 32 else 2):
            return []
        out, info, name = [], (C.c_size_t * 3)(), C.create_unicode_buffer(1024)
        for i in range(min(need.value // C.sizeof(C.c_void_p), 2048)):
            psapi.GetModuleFileNameExW(self.h, arr[i], name, 1024)
            psapi.GetModuleInformation(self.h, arr[i], info, C.sizeof(info))
            out.append((arr[i], info[1] & 0xFFFFFFFF, name.value))
        return out

    def export(self, dll, func):
        """Địa chỉ một hàm trong dll của game (đọc bảng export, chạy được cho cả game 32-bit)."""
        base = next((b for b, _, p in self.modules() if p.lower().endswith("\\" + dll.lower())), None)
        if not base:
            return None
        u32 = lambda a: struct.unpack("<I", self.read(a, 4))[0]
        pe = base + u32(base + 60)
        magic = struct.unpack("<H", self.read(pe + 24, 2))[0]
        ex = base + u32(pe + 24 + (112 if magic == 0x20B else 96))
        n, funcs, names, ords = struct.unpack("<IIII", self.read(ex + 24, 16))
        rn = struct.unpack(f"<{n}I", self.read(base + names, 4 * n))
        lo, hi, want = 0, n - 1, func.encode()
        while lo <= hi:
            m = (lo + hi) // 2
            s = self.read(base + rn[m], 64).split(b"\0")[0]
            if s == want:
                o = struct.unpack("<H", self.read(base + ords + 2 * m, 2))[0]
                return base + u32(base + funcs + 4 * o)
            lo, hi = (m + 1, hi) if s < want else (lo, m - 1)
        return None

    def inject(self, dll):
        """Nạp một dll vào game."""
        fn = self.export("kernel32.dll", "LoadLibraryW")
        if not fn:
            raise ToolError("Không tìm được chỗ nạp phần chỉnh tốc độ vào game.")
        s = (str(dll) + "\0").encode("utf-16-le")
        mem = k32.VirtualAllocEx(self.h, None, len(s), 0x3000, 4)
        self.write(mem, s)
        t = k32.CreateRemoteThread(self.h, None, 0, C.c_void_p(fn), C.c_void_p(mem), 0, None)
        if not t:
            raise ToolError("Windows chặn việc chỉnh tốc độ game này.")
        k32.WaitForSingleObject(t, 10000)
        k32.CloseHandle(t)
        k32.VirtualFreeEx(self.h, C.c_void_p(mem), 0, 0x8000)
        if not any(os.path.normcase(p) == os.path.normcase(str(dll)) for _, _, p in self.modules()):
            raise ToolError("Game không nạp được phần chỉnh tốc độ. Xem Windows Security có vừa chặn file toc_do không.")
