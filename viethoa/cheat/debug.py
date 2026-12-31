"""Tìm lệnh nào trong game ghi vào một ô nhớ (như F6 của Cheat Engine), rồi tắt hoặc bật lại lệnh đó."""
import ctypes as C
import struct
import threading
import time
from ctypes import wintypes as W

from ..core import ToolError
from .winmem import WIN

CTX64 = dict(size=1232, flags=(0x30, 0x100011), dr=(0x48, 0x50, 0x58, 0x60), dr6=0x68, dr7=0x70, ip=0xF8, f="<Q")
CTX32 = dict(size=716, flags=(0, 0x10011), dr=(4, 8, 12, 16), dr6=20, dr7=24, ip=184, f="<I")


class Watch:
    """Theo dõi tối đa 4 ô. Windows bắt mọi việc phải nằm trên đúng một luồng nên chạy riêng."""

    def __init__(self, proc, addrs, seconds=30):
        if not WIN:
            raise ToolError("Chỉ chạy trên Windows.")
        self.proc, self.addrs, self.seconds = proc, addrs[:4], seconds
        self.hits, self.error, self.stop, self.ready = {}, None, threading.Event(), threading.Event()
        self.c = CTX64 if proc.bits == 64 else CTX32
        self.t = threading.Thread(target=self.run, daemon=True)
        self.t.start()

    def api(self):
        k = C.WinDLL("kernel32", use_last_error=True)
        for n, a in (("GetThreadContext", [W.HANDLE, C.c_void_p]), ("SetThreadContext", [W.HANDLE, C.c_void_p]),
                     ("Wow64GetThreadContext", [W.HANDLE, C.c_void_p]), ("Wow64SetThreadContext", [W.HANDLE, C.c_void_p]),
                     ("WaitForDebugEvent", [C.c_void_p, W.DWORD]), ("ContinueDebugEvent", [W.DWORD, W.DWORD, W.DWORD]),
                     ("DebugActiveProcess", [W.DWORD]), ("DebugActiveProcessStop", [W.DWORD]), ("DebugSetProcessKillOnExit", [W.BOOL]),
                     ("CloseHandle", [W.HANDLE])):
            getattr(k, n).argtypes, getattr(k, n).restype = a, W.BOOL
        for n in ("SuspendThread", "ResumeThread"):
            getattr(k, n).argtypes, getattr(k, n).restype = [W.HANDLE], W.DWORD
        w = "Wow64" if self.proc.bits == 32 else ""
        self.get, self.put = getattr(k, w + "GetThreadContext"), getattr(k, w + "SetThreadContext")
        return k

    def ctx(self, th):
        raw = (C.c_char * (self.c["size"] + 16))()
        off = -C.addressof(raw) % 16                 # CONTEXT phải nằm ở địa chỉ chia hết cho 16
        buf = (C.c_char * self.c["size"]).from_buffer(raw, off)
        struct.pack_into("<I", buf, *self.c["flags"])
        return buf if self.get(th, buf) else None

    def arm(self, th, on=True):
        buf = self.ctx(th)
        if buf is None:
            return
        f, dr7 = self.c["f"], 0
        for i, a in enumerate(self.addrs if on else []):
            struct.pack_into(f, buf, self.c["dr"][i], a)
            dr7 |= 1 << (2 * i) | 0b1101 << (16 + 4 * i)       # bắt khi GHI, 4 byte
        struct.pack_into(f, buf, self.c["dr6"], 0)
        struct.pack_into(f, buf, self.c["dr7"], dr7)
        self.put(th, buf)

    def run(self):
        k, threads, armed = self.api(), {}, False
        if not k.DebugActiveProcess(self.proc.pid):
            self.error = "Windows không cho theo dõi game này."
            self.ready.set()
            return
        k.DebugSetProcessKillOnExit(False)
        ev, end = (C.c_char * 256)(), time.time() + self.seconds
        try:
            while True:
                closing = self.stop.is_set() or time.time() > end
                if not k.WaitForDebugEvent(ev, 0 if closing else 100):
                    if closing:
                        break
                    continue
                code, pid, tid = struct.unpack_from("<III", ev, 0)
                go = 0x00010002                      # DBG_CONTINUE
                if code == 1:
                    ex = struct.unpack_from("<I", ev, 16)[0]
                    if ex in (0x80000004, 0x4000001E) and tid in threads and armed:
                        self.hit(threads[tid])
                    elif ex in (0x80000003, 0x4000001F) and not armed:
                        armed = True
                        for th in threads.values():
                            self.arm(th)
                        self.ready.set()
                    elif ex not in (0x80000003, 0x4000001F):
                        go = 0x80010001              # lỗi của game thì để game tự xử
                elif code in (2, 3):
                    th = struct.unpack_from("<Q", ev, 16 if code == 2 else 32)[0]
                    threads[tid] = th
                    if code == 3:
                        k.CloseHandle(struct.unpack_from("<Q", ev, 16)[0])
                    if armed:
                        self.arm(th)
                elif code == 4:
                    threads.pop(tid, None)
                elif code == 6:
                    h = struct.unpack_from("<Q", ev, 16)[0]
                    if h:
                        k.CloseHandle(h)
                k.ContinueDebugEvent(pid, tid, go)
                if code == 5:
                    self.error = "Game vừa tắt."
                    return
                if closing and not getattr(self, "clean", False):
                    self.clean = True
                    self.disarm(k, threads)
        finally:
            self.disarm(k, threads)
            while k.WaitForDebugEvent(ev, 0):        # báo hiệu còn sót thì nuốt nốt rồi mới nhả game ra
                code, pid, tid = struct.unpack_from("<III", ev, 0)
                ex = struct.unpack_from("<I", ev, 16)[0]
                k.ContinueDebugEvent(pid, tid, 0x80010001 if code == 1 and ex not in (0x80000003, 0x80000004, 0x4000001E, 0x4000001F) else 0x00010002)
            k.DebugActiveProcessStop(self.proc.pid)
            self.ready.set()

    def disarm(self, k, threads):
        for th in threads.values():
            if k.SuspendThread(th) != 0xFFFFFFFF:
                self.arm(th, False)
                k.ResumeThread(th)

    def hit(self, th):
        buf = self.ctx(th)
        if buf is None:
            return
        ip = struct.unpack_from(self.c["f"], buf, self.c["ip"])[0]
        self.hits[ip] = self.hits.get(ip, 0) + 1
        struct.pack_into(self.c["f"], buf, self.c["dr6"], 0)
        self.put(th, buf)

    def result(self):
        """[(lệnh, số lần)], lệnh nào ghi nhiều nhất đứng trước."""
        self.stop.set()
        self.t.join(5)
        if self.error and not self.hits:
            raise ToolError(self.error)
        out = [(c, n) for ip, n in sorted(self.hits.items(), key=lambda x: -x[1]) if (c := Code.before(self.proc, ip))]
        return out


class Code:
    """Một lệnh máy trong game, tắt bật được."""

    def __init__(self, proc, addr, raw, text, home=None):
        self.proc, self.addr, self.raw, self.text, self.home, self.off = proc, addr, raw, text, home, False

    @classmethod
    def before(cls, proc, ip):
        """Bẫy báo sau khi lệnh chạy xong, nên phải lần ngược về lệnh đứng ngay trước ip."""
        import capstone
        md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64 if proc.bits == 64 else capstone.CS_MODE_32)
        raw, votes = proc.read(ip - 80, 80), {}
        if len(raw) < 80:
            raw = proc.read(ip - 16, 16).rjust(80, b"\xCC")
        for s in range(80):
            last = None
            for i in md.disasm(raw[s:], ip - 80 + s):
                last = i
            if last and last.address + last.size == ip and "[" in last.op_str.split(",")[0]:
                votes.setdefault(last.address, [0, last])[0] += 1
        if not votes:
            return None
        i = max(votes.values(), key=lambda v: v[0])[1]
        home = next(((p.rsplit("\\", 1)[-1], i.address - b) for b, n, p in proc.modules() if b <= i.address < b + n), None)
        return cls(proc, i.address, bytes(i.bytes), f"{i.mnemonic} {i.op_str}", home)

    def toggle(self):
        want, put = (b"\x90" * len(self.raw), self.raw) if self.off else (self.raw, b"\x90" * len(self.raw))
        if self.proc.read(self.addr, len(self.raw)) != want:
            raise ToolError("Đoạn code này đã bị thay đổi, tool không đụng vào nữa.")
        if not self.proc.write(self.addr, put, code=True):
            raise ToolError("Game không cho sửa đoạn code này.")
        self.off = not self.off
        return self.off
