"""Dò con số trong RAM, có chống số ảo.

Game hay giữ một con số ở nhiều chỗ: vài bản thật và vài bản chỉ để hiển thị. Có game còn dời số
sang chỗ khác mỗi lần đổi, nên cách "Next Scan" thường bị mất dấu. Ở đây mỗi bước đều quét lại cả RAM,
rồi nối ô cũ với ô mới bằng dấu vân tay: các byte nằm quanh con số. Byte càng hiếm trong RAM thì càng
đáng tin, đo bằng số bit thông tin. Có game (Unreal dùng cây bất biến) để con số trơ trọi trong một ô riêng,
đặc điểm nhận dạng lại nằm ở chỗ trỏ tới ô đó, nên dấu vân tay lấy cả ở con trỏ cha.
"""
import struct
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from ..core import ToolError

I32, F32, F64 = 0, 1, 2
TYPES = {I32: ("<i4", "số nguyên"), F32: ("<f4", "số thập phân"), F64: ("<f8", "số thập phân lớn")}
SIDE = 16                       # số từ 4 byte lấy mỗi bên
SPAN = SIDE * 2 + 2             # 2 từ ở giữa là chính con số (double chiếm cả 2)
CHUNK = 32 << 20
MAX_HITS, MAX_CTX = 6_000_000, 400_000
MAX_PAR_FROM, MAX_PAR, REACH = 60_000, 500_000, 0x40
FEW = 40                        # còn từng này ô thì cho sửa
OK_BITS = 24                    # dấu vân tay từ mức này trở lên mới coi là chắc


def pack(kind, v):
    if kind == I32:
        return struct.pack("<i", max(-2**31, min(2**31 - 1, int(round(v)))))
    return struct.pack("<f" if kind == F32 else "<d", float(v))


def unpack(kind, b):
    n = 8 if kind == F64 else 4
    return struct.unpack({I32: "<i", F32: "<f", F64: "<d"}[kind], b[:n])[0] if len(b) >= n else None


class Rarity:
    """Một từ 4 byte hiếm cỡ nào trong RAM của game này, tính bằng bit."""

    def __init__(self, sample):
        self.total = max(len(sample), 1)
        self.words, self.count = np.unique(sample, return_counts=True) if len(sample) else (np.zeros(1, "u4"), np.ones(1, "i8"))

    def bits(self, w):
        i = np.searchsorted(self.words, w).clip(0, len(self.words) - 1)
        n = np.where(self.words[i] == w, self.count[i], 0)
        b = np.log2(self.total / np.maximum(n, 1)).clip(0, 20)
        return np.where(w == 0, 0, b)


class Hits:
    """Các ô tìm được. par: các con trỏ trỏ tới ô (child: thứ tự ô, off: ô cách đầu khối bao nhiêu byte)."""

    def __init__(self, addr, kind, ctx=None, stable=None, moved=None, child=None, off=None):
        self.addr, self.kind, self.ctx = addr, kind, ctx
        self.stable = np.ones(ctx.shape, bool) if stable is None and ctx is not None else stable
        self.moved = np.zeros(len(addr), bool) if moved is None else moved
        self.child, self.off, self.par = child, off, None

    def __len__(self):
        return len(self.addr)

    def pick(self, m):
        f = lambda x: None if x is None else x[m]
        h = Hits(self.addr[m], self.kind[m], f(self.ctx), f(self.stable), self.moved[m], f(self.child), f(self.off))
        if self.par is not None:                     # m là danh sách thứ tự
            back = np.full(len(self), -1)
            back[m] = np.arange(len(m))
            h.par = self.par.pick(np.flatnonzero(back[self.par.child] >= 0))
            h.par.child = back[h.par.child]
        return h


def match_value(block, v, whole):
    """Các vị trí (theo từ 4 byte) trong block mang giá trị v. Trả về [(kiểu, chỉ số)]."""
    out = []
    if whole and -2**31 <= v < 2**31:
        out.append((I32, np.flatnonzero(block.view("<i4") == int(v))))
    tol = 1.0 if whole else 0.051                    # game hay làm tròn khi hiện lên màn hình
    lo, hi = v - tol, v + tol
    with np.errstate(all="ignore"):
        f = block.view("<f4")
        out.append((F32, np.flatnonzero((f > np.float32(lo)) & (f < np.float32(hi)))))
        d = block[: len(block) // 2 * 2].view("<f8")
        out.append((F64, np.flatnonzero((d > lo) & (d < hi)) * 2))
    return out


class Scanner:
    def __init__(self, mem, threads=4):
        self.mem, self.threads, self._rare = mem, threads, None

    def chunks(self):
        for base, size in self.mem.regions():
            for o in range(0, size, CHUNK):
                yield base, size, o

    def load(self, base, size, o, side=SIDE * 4):
        """Đọc một khúc, kèm lề hai bên để lấy dấu vân tay. Trả về (mảng từ, số từ lề trái, số từ thật)."""
        a, e = max(0, o - side), min(size, o + CHUNK + side + 8)
        raw = self.mem.read(base + a, e - a)
        w = np.frombuffer(raw, "<u4", len(raw) // 4)
        left = (o - a) // 4
        return w, left, max(0, min(len(w) - left, CHUNK // 4))

    def run(self, fn, progress=None):
        jobs = list(self.chunks())
        total, done, out = sum(min(CHUNK, s - o) for _, s, o in jobs) or 1, 0, []
        with ThreadPoolExecutor(self.threads) as ex:
            for (b, s, o), r in zip(jobs, ex.map(lambda j: fn(*j), jobs)):
                done += min(CHUNK, s - o)
                if r is not None:
                    out.append(r)
                if progress:
                    progress(done / total)
        return out

    @property
    def rarity(self):
        if self._rare is None:
            jobs, rng, got = list(self.chunks()), np.random.default_rng(1), []
            total = sum(min(CHUNK, s - o) for _, s, o in jobs) or 1
            for b, s, o in jobs:
                n = min(CHUNK, s - o)
                for _ in range(max(1, int(256 * n / total))):
                    a = int(rng.integers(0, max(1, n - 32768))) & ~3
                    raw = self.mem.read(b + o + a, min(32768, n - a))
                    got.append(np.frombuffer(raw, "<u4", len(raw) // 4))
            self._rare = Rarity(np.concatenate(got) if got else np.zeros(0, "u4"))
        return self._rare

    def value(self, v, progress=None, ctx=True):
        """Mọi ô nhớ đang mang số v."""
        whole = float(v).is_integer()
        if abs(v) < 2 and whole:
            raise ToolError("Số 0 và 1 nằm khắp nơi trong RAM. Kiếm số lớn hơn rồi dò, hoặc dùng cách Tăng / Giảm.")

        def job(base, size, o):
            w, left, n = self.load(base, size, o)
            pad = np.concatenate([np.zeros(SIDE, "<u4"), w, np.zeros(SIDE + 2, "<u4")]) if ctx else None
            res = []
            body = w[left:left + n + 1]              # thêm 1 từ để double vắt qua mép vẫn thấy
            for kind, i in match_value(body[: n] if kind_even(base + o) else body, v, whole):
                i = i[i < n]
                if len(i):
                    c = pad[(i + left)[:, None] + np.arange(SPAN)] if ctx and len(i) <= MAX_CTX else None
                    res.append((base + o + i.astype("i8") * 4, np.full(len(i), kind, "u1"), c))
            return res

        parts = [x for r in self.run(job, progress) for x in r]
        n = sum(len(p[0]) for p in parts)
        if n > MAX_HITS:
            raise ToolError(f"Có hơn {n // 1_000_000} triệu ô mang số này. Làm cho số lớn và lạ hơn rồi dò lại.")
        if not parts:
            return Hits(np.zeros(0, "i8"), np.zeros(0, "u1"), np.zeros((0, SPAN), "u4"))
        full = n <= MAX_CTX and all(p[2] is not None for p in parts)
        return Hits(np.concatenate([p[0] for p in parts]), np.concatenate([p[1] for p in parts]),
                    np.concatenate([p[2] for p in parts]) if full and ctx else None)

    def parents(self, h, progress=None):
        """Mọi con trỏ trong RAM trỏ tới ngay trước các ô trong h."""
        if not len(h) or len(h) > MAX_PAR_FROM:
            return None
        order = np.argsort(h.addr, kind="stable")
        a = h.addr[order]
        wide = getattr(self.mem, "bits", 64) == 64
        lut = np.zeros(1 << 20, bool)
        for d in (0, REACH):
            lut[((a - d) >> 12) & 0xFFFFF] = True

        def job(base, size, o):
            w, left, n = self.load(base, size, o)
            body = w[left:left + n]
            q = body[: n // 2 * 2].view("<u8") if wide else body
            i = np.flatnonzero(lut[(q >> (12)) & 0xFFFFF])
            p = q[i].astype("i8")
            m = (p >= a[0] - REACH) & (p <= a[-1])
            i, p = i[m], p[m]
            lo, hi = np.searchsorted(a, p, "left"), np.searchsorted(a, p + REACH, "right")
            cnt = np.minimum(hi - lo, 8)
            if not cnt.sum():
                return None
            src = np.repeat(np.arange(len(i)), cnt)
            kid = lo[src] + np.arange(len(src)) - np.repeat(np.cumsum(cnt) - cnt, cnt)
            at = i[src] * (2 if wide else 1)
            pad = np.concatenate([np.zeros(SIDE, "<u4"), w, np.zeros(SIDE + 2, "<u4")])
            if len(at) > MAX_PAR:
                return "nhieu"
            return base + o + at.astype("i8") * 4, order[kid], a[kid] - p[src], pad[(at + left)[:, None] + np.arange(SPAN)]

        parts = self.run(job, progress)
        if any(isinstance(x, str) for x in parts) or sum(len(x[0]) for x in parts) > MAX_PAR:
            return None
        if not parts:
            return None
        addr, kid, off, ctx = (np.concatenate([x[i] for x in parts]) for i in range(4))
        return Hits(addr, h.kind[kid], ctx, child=kid, off=off)

    def solid(self, ctx, stable):
        """Bỏ các từ là con trỏ tới vùng nhớ động: chỗ đó đổi liên tục, không dùng để nhận dạng được."""
        regs = np.array(self.mem.regions(), "i8").reshape(-1, 2)
        keep = stable & ~SELF
        if getattr(self.mem, "bits", 64) == 64:
            q = ctx.reshape(-1, 2).view("<u8")[:, 0]
        else:
            q = ctx.astype("u8")
        q = np.where(q < 1 << 62, q, 0).astype("i8")
        i = (np.searchsorted(regs[:, 0], q, "right") - 1).clip(0) if len(regs) else np.zeros(len(q), int)
        hit = (q >= regs[i, 0]) & (q < regs[i].sum(1)) & (q > 0xFFFF) if len(regs) else np.zeros(len(q), bool)
        return keep & ~(np.repeat(hit, 2) if len(q) * 2 == SPAN else hit)

    def context(self, addr):
        raw = self.mem.read(addr - SIDE * 4, SPAN * 4)
        if len(raw) == SPAN * 4:
            return np.frombuffer(raw, "<u4").copy()
        out = np.zeros(SPAN, "u4")                   # ô nằm sát mép vùng nhớ
        for i in range(SPAN):
            b = self.mem.read(addr + (i - SIDE) * 4, 4)
            if len(b) == 4:
                out[i] = struct.unpack("<I", b)[0]
        return out


def kind_even(a):
    return a % 8 == 0


SELF = np.zeros(SPAN, bool)
SELF[SIDE:SIDE + 2] = True


def link(old, new, rare):
    """Nối ô cũ với ô mới. Trả về (chỉ số mới, chỉ số cũ, có dời chỗ không)."""
    pos = {}
    tag_o = old.kind.astype("i8") if old.off is None else old.kind.astype("i8") * 4096 + old.off
    tag_n = new.kind.astype("i8") if new.off is None else new.kind.astype("i8") * 4096 + new.off
    order = np.lexsort((old.kind, old.addr))
    key_o, key_n = old.addr[order] * 4 + old.kind[order], new.addr * 4 + new.kind
    if len(old) and old.off is None:
        i = np.searchsorted(key_o, key_n).clip(0, len(old) - 1)
        same = key_o[i] == key_n
        for n, o in zip(np.flatnonzero(same), order[i[same]]):
            pos[int(n)] = (int(o), False)
    if old.ctx is None or new.ctx is None or not len(old) or not len(new):
        return pos
    rest = np.array([n for n in range(len(new)) if n not in pos], "i8")
    if not len(rest):
        return pos
    need = max(OK_BITS, np.log2(float(len(old)) * len(rest) + 1) + 8)
    pairs, weight = [], []
    for c in np.flatnonzero(~SELF):
        col = old.ctx[:, c]
        live = np.flatnonzero(old.stable[:, c] & (col != 0))
        if not len(live):
            continue
        live = live[np.argsort(col[live], kind="stable")]
        srt, q = col[live], new.ctx[rest, c]
        a, b = np.searchsorted(srt, q, "left"), np.searchsorted(srt, q, "right")
        w = rare.bits(q)
        use = np.flatnonzero((b > a) & (b - a <= 64) & (w > 2))
        if not len(use):
            continue
        cnt = (b - a)[use]
        src = np.repeat(use, cnt)
        off = np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt)
        pairs.append(rest[src] * len(old) + live[np.repeat(a[use], cnt) + off])
        weight.append(w[src])
    if not pairs:
        return pos
    u, inv = np.unique(np.concatenate(pairs), return_inverse=True)
    score = np.bincount(inv, np.concatenate(weight))
    n_id, o_id = u // len(old), u % len(old)
    good = (score >= need) & (tag_o[o_id] == tag_n[n_id])
    top = np.zeros(len(old))                         # mỗi ô cũ chỉ đi về nơi giống nó nhất, ô anh em kề bên thì bỏ
    np.maximum.at(top, o_id[good], score[good])
    for o, moved in pos.values():
        top[o] = np.inf                              # ô vẫn đứng yên thì không thể dời đi đâu nữa
    good &= score >= 0.95 * top[o_id]
    for k in np.flatnonzero(good)[np.argsort(-score[good], kind="stable")]:
        pos.setdefault(int(n_id[k]), (int(o_id[k]), True))
    return pos


class Guided:
    """Dò kiểu hỏi đáp: nhập số đang có, chơi cho số đổi, nhập số mới, lặp tới khi còn vài ô."""

    def __init__(self, scanner):
        self.sc, self.hits, self.values = scanner, None, []

    def feed(self, v, progress=None):
        if self.values and v == self.values[-1]:
            raise ToolError("Số này giống lần trước. Vào game làm cho nó đổi đã.")
        half = progress and (lambda f: progress(f / 2))
        new = self.sc.value(v, half)
        new.par = self.sc.parents(new, progress and (lambda f: progress(.5 + f / 2)))
        old = self.hits
        if old is not None and (old.ctx is not None or len(old) * 4 < len(new)):
            pos, via = link(old, new, self.sc.rarity), {}
            if old.par is not None and new.par is not None:
                for n, (o, _) in link(old.par, new.par, self.sc.rarity).items():
                    kid = int(new.par.child[n])
                    new.par.stable[n] = old.par.stable[o] & (old.par.ctx[o] == new.par.ctx[n])
                    via.setdefault(kid, []).append(n)
                    pos.setdefault(kid, (int(old.par.child[o]), True))
            if not pos:
                self.reset()
                raise ToolError("Không ô nào khớp cả hai số. Coi lại số vừa nhập, rồi dò từ đầu.")
            n = np.array(sorted(pos))
            o = np.array([pos[i][0] for i in n])
            moved = np.array([pos[i][1] for i in n])
            if via:                                  # cha nào nối được mới giữ, ô không có cha nối được thì giữ hết
                kept = {x for v2 in via.values() for x in v2}
                new.par = new.par.pick(np.array([i for i in range(len(new.par)) if i in kept or int(new.par.child[i]) not in via]))
            new = new.pick(n)
            if new.ctx is not None and old.ctx is not None:
                new.stable = old.stable[o] & (old.ctx[o] == new.ctx)
            new.moved = old.moved[o] | moved
        self.hits = new
        self.values.append(v)
        return len(new)

    def reset(self):
        self.hits, self.values = None, []

    @property
    def done(self):
        """Đủ ít để sửa thử."""
        return len(self.values) > 1 and (len(self.hits) <= FEW or 0 < self.still <= FEW)

    @property
    def still(self):
        """Số ô nằm yên một chỗ từ lần dò đầu, kiểu Cheat Engine."""
        return int((~self.hits.moved).sum())

    def result(self):
        h, sc = self.hits, self.sc
        if len(h) > FEW:                             # ô dời chỗ còn nhiều quá thì chỉ lấy ô đứng yên
            h = h.pick(np.flatnonzero(~h.moved))
        ctx = h.ctx if h.ctx is not None else np.array([sc.context(int(a)) for a in h.addr])
        st = h.stable if h.stable is not None else np.ones(ctx.shape, bool)
        via = {}
        if h.par is not None:
            for i in range(len(h.par)):
                m = sc.solid(h.par.ctx[i], h.par.stable[i])
                b = float(sc.rarity.bits(h.par.ctx[i])[m].sum())
                k = int(h.par.child[i])
                if b >= OK_BITS and b > via.get(k, (0,))[0]:
                    via[k] = (b, Via(int(h.par.addr[i]), int(h.par.off[i]), h.par.ctx[i].copy(), m))
        return [Copy(int(h.addr[i]), int(h.kind[i]), ctx[i].copy(), sc.solid(ctx[i], st[i]), bool(h.moved[i]),
                     via.get(i, (0, None))[1]) for i in range(len(h))]


def same(sc, old, now, mask, part=0.6):
    """Còn giống dấu vân tay cũ tới mức nào."""
    m = mask & (old != 0)
    if not m.any():
        return None
    b = sc.rarity.bits(old)[m]
    return float(b[(now == old)[m]].sum()) >= part * float(b.sum())


class Via:
    """Con trỏ cha: chỗ trong RAM trỏ tới khối chứa con số."""

    def __init__(self, addr, off, ctx, stable):
        self.addr, self.off, self.ctx, self.stable = addr, off, ctx, stable

    def follow(self, sc):
        """Đi theo con trỏ tới con số. Con trỏ không còn đúng thì trả về None."""
        now = sc.context(self.addr)
        if not same(sc, self.ctx, now, self.stable, 0.85):
            return None
        return deref(sc, now) + self.off


def deref(sc, ctx):
    return int(ctx[SIDE]) | (int(ctx[SIDE + 1]) << 32 if getattr(sc.mem, "bits", 64) == 64 else 0)


class Copy:
    """Một ô nhớ mang con số, kèm dấu vân tay."""

    def __init__(self, addr, kind, ctx, stable, moved=False, via=None):
        self.addr, self.kind, self.ctx, self.stable, self.moved, self.via = addr, kind, ctx, stable, moved, via
        self.moved = moved or via is not None         # địa chỉ có thể trùng chỗ cũ do Windows cấp lại, đừng tin là đứng yên
        self.still = not moved                       # mọi lần dò đều nằm đúng một chỗ
        self.lost = False

    def strength(self, rare):
        b = float(rare.bits(self.ctx)[self.stable].sum())
        return max(b, float(rare.bits(self.via.ctx)[self.via.stable].sum())) if self.via else b

    def intact(self, sc):
        """Chỗ này còn là con số cũ không? Game trả vùng nhớ lại rồi mà cứ ghi vào là văng game."""
        if self.via:
            a = self.via.follow(sc)
            if a and Unknown.sane(self.kind, np.array([unpack(self.kind, sc.mem.read(a, 8)) or 0]))[0]:
                self.addr = a                        # số vừa bị dời, đi theo luôn
                return True
            if not self.still:
                return False
        ok = same(sc, self.ctx, sc.context(self.addr), self.stable)
        return bool(len(sc.mem.read(self.addr, 4))) if ok is None else ok

    def get(self, mem):
        return unpack(self.kind, mem.read(self.addr, 8 if self.kind == F64 else 4))

    def set(self, mem, v):
        return mem.write(self.addr, pack(self.kind, v))


def by_pattern(sc, pats, progress=None, part=0.85):
    """Tìm mọi chỗ trong RAM giống các dấu vân tay [(ctx, mask)]. Trả về [(điểm, thứ tự mẫu, địa chỉ, ctx)]."""
    keys = []
    for n, (ctx, mask) in enumerate(pats):
        w = np.where(mask, sc.rarity.bits(ctx), 0)
        if w.sum() >= OK_BITS:
            k = int(w.argmax())
            keys.append((n, ctx, w, k, int(ctx[k])))
    if not keys:
        return []

    def job(base, size, o):
        w, left, n = sc.load(base, size, o)
        pad, res = np.concatenate([np.zeros(SPAN, "<u4"), w, np.zeros(SPAN, "<u4")]), []
        found = {}
        for no, want, bits, k, word in keys:
            if word not in found:
                found[word] = np.flatnonzero(w[left:left + n] == word)
            i = found[word]
            s = i + left - k + SPAN                  # đầu cửa sổ trong pad
            m = (s >= 0) & (s + SPAN <= len(pad))
            i, s = i[m], s[m]
            got = np.zeros(len(i))
            for c in np.flatnonzero(bits):
                got += (pad[s + c] == want[c]) * bits[c]
            for j in np.flatnonzero(got >= max(OK_BITS, part * bits.sum())):
                p = int(s[j])
                res.append((float(got[j]), no, base + o + (int(i[j]) + SIDE - k) * 4, pad[p:p + SPAN].copy()))
        return res

    return [x for r in sc.run(job, progress) for x in r]


def relocate(sc, copies, value=None, progress=None):
    """Tìm lại các bản đã dời chỗ, theo dấu vân tay của chính nó và của con trỏ cha.
    Biết số hiện tại thì lọc thêm theo số."""
    pats, owner = [], []
    for c in copies:
        if c.via:
            pats.append((c.via.ctx, c.via.stable)); owner.append((c, True))
        else:
            pats.append((c.ctx, c.stable)); owner.append((c, False))
    best, top = {}, {}
    for score, n, addr, ctx in sorted(by_pattern(sc, pats, progress, 0.85 if value is None else 0.65), key=lambda x: -x[0]):
        c, up = owner[n]
        a = deref(sc, ctx) + c.via.off if up else addr
        v = unpack(c.kind, sc.mem.read(a, 8 if c.kind == F64 else 4))
        if v is None or not Unknown.sane(c.kind, np.array([v]))[0] or (value is not None and abs(v - value) >= 1):
            continue
        if score < 0.9 * top.setdefault(n, score):
            continue
        new = Copy(a, c.kind, sc.context(a) if up else ctx, c.stable, True, Via(addr, c.via.off, ctx, c.via.stable) if up else None)
        best.setdefault((a, c.kind), new)
    if len(best) > max(12, 4 * len(copies)):
        return []                                    # giống nhau quá nhiều, ghi bừa là hỏng game
    return list(best.values())


class Unknown:
    """Dò khi game không hiện số (thanh máu chẳng hạn): chỉ cần biết vừa tăng, vừa giảm hay đứng yên."""

    def __init__(self, scanner, limit=3 << 30):
        self.sc, self.limit = scanner, limit
        self.snap, self.hits, self.vals, self.steps, self.skipped = None, None, None, 0, 0

    def start(self, progress=None):
        used, snap = 0, {}
        jobs = sorted(self.sc.chunks(), key=lambda j: j[1])
        total = sum(min(CHUNK, s - o) for _, s, o in jobs) or 1
        for b, s, o in jobs:
            n = min(CHUNK, s - o)
            if used + n > self.limit:
                self.skipped += n
                continue
            snap[(b, o)] = self.sc.mem.read(b + o, n)
            used += n
            if progress:
                progress(used / total)
        self.snap, self.hits, self.steps = snap, None, 1

    @staticmethod
    def sane(kind, x):
        a = np.abs(x)
        if kind == I32:
            return a < 100_000_000
        return np.isfinite(x) & ((x == 0) | ((a > 1e-3) & (a < 1e9)))

    def first(self, up, progress):
        def job(item):
            (b, o), old = item
            now = self.sc.mem.read(b + o, len(old))
            n, res = min(len(now), len(old)) // 8 * 8, []
            with np.errstate(all="ignore"):
                for kind, (t, _) in TYPES.items():
                    x, y = np.frombuffer(old, t, n // int(t[2])), np.frombuffer(now, t, n // int(t[2]))
                    m = (y > x) if up else (y < x)
                    i = np.flatnonzero(m)
                    i = i[self.sane(kind, x[i]) & self.sane(kind, y[i])]
                    if len(i):
                        res.append((b + o + i.astype("i8") * int(t[2]), np.full(len(i), kind, "u1"), y[i].astype("f8")))
            return res

        got, items = [], list(self.snap.items())
        with ThreadPoolExecutor(self.sc.threads) as ex:
            for k, r in enumerate(ex.map(job, items)):
                got += r
                if progress:
                    progress((k + 1) / len(items))
        if not got:
            raise ToolError("Không có gì đổi. Coi lại game có đang dừng không.")
        self.hits = Hits(*(np.concatenate([g[i] for g in got]) for i in (0, 1)))
        self.vals, self.snap = np.concatenate([g[2] for g in got]), None

    def current(self):
        """Đọc lại giá trị mọi ô ứng viên."""
        h, out = self.hits, np.full(len(self.hits), np.nan)
        order = np.argsort(h.addr, kind="stable")
        a, i = h.addr[order], 0
        while i < len(a):
            j = int(np.searchsorted(a, a[i] + (1 << 20)))
            raw = self.sc.mem.read(int(a[i]), int(a[j - 1] - a[i]) + 8)
            if len(raw) < int(a[j - 1] - a[i]) + 4:  # có trang đã mất, đọc từng ô
                for k in range(i, j):
                    v = unpack(int(h.kind[order[k]]), self.sc.mem.read(int(a[k]), 8))
                    out[order[k]] = np.nan if v is None else v
            else:
                raw = np.frombuffer(raw.ljust(int(a[j - 1] - a[i]) + 8, b"\0"), "u1")
                rel, idx = (a[i:j] - a[i]).astype("i8"), order[i:j]
                for kind, (t, _) in TYPES.items():
                    m = h.kind[idx] == kind
                    if m.any():
                        w = int(t[2])
                        out[idx[m]] = raw[rel[m][:, None] + np.arange(w)].copy().view(t)[:, 0]
            i = j
        return out

    def step(self, what, value=None, progress=None):
        """what: tang, giam, dung_yen, bang"""
        if self.snap is not None:
            if what not in ("tang", "giam"):
                raise ToolError("Lần đầu phải là Vừa tăng hoặc Vừa giảm.")
            self.first(what == "tang", progress)
        else:
            now, old = self.current(), self.vals
            with np.errstate(all="ignore"):
                m = {"tang": now > old, "giam": now < old, "dung_yen": now == old,
                     "bang": np.abs(now - (value or 0)) < 1}[what]
            if not m.any():
                raise ToolError("Không còn ô nào khớp. Có thể bấm nhầm một bước, chụp lại từ đầu nhé.")
            self.hits, self.vals = self.hits.pick(m), now[m]
        self.steps += 1
        return len(self.hits)

    @property
    def done(self):
        return self.hits is not None and len(self.hits) <= 40

    def result(self):
        """Dấu vân tay chỉ giữ từ nào đọc hai lần vẫn y nguyên."""
        out = []
        for a, k in zip(self.hits.addr, self.hits.kind):
            c1, c2 = self.sc.context(int(a)), self.sc.context(int(a))
            out.append(Copy(int(a), int(k), c1, self.sc.solid(c1, c1 == c2)))
        def odd(c):                                  # số tròn trịa, dương thì giống máu hơn
            v = c.get(self.sc.mem) or 0
            return (v <= 0) * 4 + (v != round(v)) * 1 + (v * 100 != round(v * 100)) * 2
        return sorted(out, key=odd)
