"""Chỉnh tốc độ game: nạp native/tocdo.c vào game, rồi đổi tốc độ qua vùng nhớ chung."""
import ctypes as C
import hashlib
import struct
import time
from pathlib import Path

from ..core import ToolError, base_dir
from .winmem import WIN


def dll_for(bits):
    """Chép dll ra chỗ cố định: bản .exe giải nén vào thư mục tạm, tắt tool là mất."""
    data = (Path(__file__).parent.parent / "native" / f"tocdo{bits}.dll").read_bytes()
    p = base_dir() / "tai-ve" / f"tocdo{bits}_{hashlib.sha256(data).hexdigest()[:8]}.dll"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return p.resolve()


class Speed:
    def __init__(self, proc):
        self.proc, self.view, self.now = proc, None, 1.0

    def open(self):
        if self.view or not WIN:
            return bool(self.view)
        k = C.WinDLL("kernel32", use_last_error=True)
        k.OpenFileMappingW.restype, k.OpenFileMappingW.argtypes = C.c_void_p, [C.c_uint32, C.c_int, C.c_wchar_p]
        k.MapViewOfFile.restype, k.MapViewOfFile.argtypes = C.c_void_p, [C.c_void_p, C.c_uint32, C.c_uint32, C.c_uint32, C.c_size_t]
        h = k.OpenFileMappingW(6, 0, f"Local\\VietHoaTocDo_{self.proc.pid}")
        self.view = k.MapViewOfFile(h, 6, 0, 0, 16) if h else None
        if self.view:
            self.now = C.c_double.from_address(self.view).value or 1.0
        return bool(self.view)

    def set(self, x):
        x = max(0.1, min(10.0, float(x)))
        if not self.open():
            if x == 1:
                return 1.0
            self.proc.inject(dll_for(self.proc.bits))
            for _ in range(50):
                if self.open() and struct.unpack("<i", C.string_at(self.view + 12, 4))[0]:
                    break
                time.sleep(0.1)
            else:
                raise ToolError("Phần chỉnh tốc độ không khởi động được trong game này.")
        C.c_double.from_address(self.view).value = x
        self.now = x
        return x
