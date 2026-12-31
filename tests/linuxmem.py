"""Đọc ghi RAM trên Linux, để thử phần dò số mà không cần Windows."""
import os


class LinuxMem:
    bits = 64

    def __init__(self, pid):
        self.pid, self.f = pid, os.open(f"/proc/{pid}/mem", os.O_RDWR)

    def regions(self, image=False):
        out = []
        with open(f"/proc/{self.pid}/maps") as f:
            lines = f.read().splitlines()
        for line in lines:
            r, perm = line.split()[:2]
            a, b = (int(x, 16) for x in r.split("-"))
            if perm.startswith("rw") and "[v" not in line:
                out.append((a, b - a))
        return out

    def modules(self):
        return []

    def read(self, a, n):
        try:
            return os.pread(self.f, n, a)
        except (OSError, OverflowError):
            return b""

    def write(self, a, d, code=False):
        try:
            return os.pwrite(self.f, d, a) == len(d)
        except OSError:
            return False

    def alive(self):
        return os.path.exists(f"/proc/{self.pid}/maps")

    def close(self):
        os.close(self.f)
