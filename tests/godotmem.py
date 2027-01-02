"""RAM giả kiểu Godot: các mảng Variant 24 byte (loại 8 byte, dữ liệu 16 byte)."""
import numpy as np

BASE = 0x2A000000000


class GodotMem:
    bits = 64

    def __init__(self, n=2_000_000):
        self.r = r = np.random.default_rng(0)
        self.v = v = np.zeros((n, 3), "<u8")
        v[:, 0] = t = r.choice([0, 2, 2, 2, 3, 4, 24], n)
        num, ptr, dec = t == 2, np.isin(t, [4, 24]), t == 3
        v[num, 1] = r.choice([0, 1, 2, 5, 35, 100, 250, 3632, 3302], num.sum(), p=[.35, .2, .15, .1, .08, .06, .05, .005, .005])
        v[ptr, 1] = BASE + r.integers(0, n * 3, ptr.sum()) * 8
        v[dec, 1] = r.random(dec.sum()).view("u8")
        self.b = v.reshape(-1).view("u1")
        self.cells = [1000, 50_000, 90_000]
        self.at = [BASE + 24 * c + 8 for c in self.cells]
        v[self.cells, 0] = 2

    def put(self, x):
        self.v[self.cells, 1] = x

    def values(self):
        return [int(x) for x in self.v[self.cells, 1]]

    def churn(self, n=20_000):
        """Game chạy: các ô khác đổi chỗ cho nhau."""
        near = np.concatenate([np.arange(c - 4, c + 5) for c in self.cells])
        i = np.setdiff1d(self.r.integers(0, len(self.v), n), near)
        self.v[i] = self.v[self.r.permutation(i)]

    def regions(self, image=False):
        return [(BASE, len(self.b))]

    def modules(self):
        return []

    def read(self, a, n):
        o = a - BASE
        return self.b[o:o + n].tobytes() if 0 <= o < len(self.b) else b""

    def write(self, a, d, code=False):
        o = a - BASE
        if not 0 <= o < len(self.b):
            return False
        self.b[o:o + len(d)] = np.frombuffer(d, "u1")
        return True

    def alive(self):
        return True

    def close(self):
        pass
