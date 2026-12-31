"""Phím tắt bấm được ngay trong game. Chỉ hỏi Windows đúng các phím trong bảng này."""
import ctypes
import threading

from .winmem import WIN

CTRL, SHIFT, F1 = 0x11, 0x10, 0x70


class Hotkeys:
    """fn(tên lệnh, số thứ tự): cong/khoa kèm thứ tự món, cham, nhanh, thuong."""

    def __init__(self, fn):
        self.fn, self.stop = fn, threading.Event()
        if WIN:
            threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        down = ctypes.WinDLL("user32").GetAsyncKeyState
        down.restype = ctypes.c_short
        held = set()
        while not self.stop.wait(0.03):
            if not down(CTRL) & 0x8000:
                held.clear()
                continue
            for n in range(11):
                if not down(F1 + n) & 0x8000:
                    held.discard(n)
                elif n not in held:
                    held.add(n)
                    shift = bool(down(SHIFT) & 0x8000)
                    if n < 6:
                        self.call("khoa" if shift else "cong", n)
                    elif n > 7 and not shift:
                        self.call(("cham", "nhanh", "thuong")[n - 8], 0)

    def call(self, what, n):
        import winsound
        try:
            ok = self.fn(what, n)
        except Exception:
            ok = False
        if ok is not None:
            winsound.Beep(1200 if ok else 300, 70)
