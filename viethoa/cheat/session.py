"""Một buổi cheat: game đang mở, các món đã tìm được, khoá số, hoàn tác, công thức lưu theo game."""
import json
import threading
import time

import numpy as np

from ..core import ToolError
from .find import OK_BITS, SPAN, Copy, Guided, Scanner, Unknown, Via, relocate

EVERY = 0.1                 # nhịp khoá số
AGAIN = 3.0                 # dời chỗ thì tối đa 3 giây tìm lại một lần


def spot(sc, copies, value=None, progress=None):
    """Tìm lại cho đủ bản. Thiếu mà các bản thấy được đều nói cùng một số thì tìm thêm lần nữa theo số đó, dễ tính hơn."""
    new = relocate(sc, copies, value, progress)
    if value is None and new and len(new) < len(copies):
        vals = [c.get(sc.mem) for c in new]
        if max(vals) - min(vals) < 1:
            more = relocate(sc, copies, vals[0], progress)
            new = more if len(more) > len(new) else new
    return new


class Item:
    """Một món: Tiền, Máu..."""

    def __init__(self, name, copies, sc):
        self.name, self.copies = name, copies
        self.lock, self.target, self.undo = None, None, None     # lock: None, giu, khong_giam
        self.lost, self.seek_at, self.step = False, 0, 0
        self.edited = None
        self.want = max(1, sum(c.strength(sc.rarity) >= OK_BITS for c in copies))     # số bản nhận dạng được, tìm lại phải đủ

    @property
    def moves(self):
        return any(c.moved for c in self.copies)

    def value(self, sc):
        """Số đang dùng: chỉ hỏi các bản còn đúng chỗ, đa số nói sao thì vậy."""
        got = []
        for c in self.copies:
            c.lost = not c.intact(sc)
            v = None if c.lost else c.get(sc.mem)
            if v is not None and Unknown.sane(c.kind, np.array([v]))[0]:
                got.append(v)
        return max(got, key=lambda v: sum(abs(v - x) < 1 for x in got)) if got else None


class Session:
    def __init__(self, mem, folder=None, store=None):
        self.mem, self.sc, self.store = mem, Scanner(mem), store
        self.items, self.guided, self.unknown = [], None, None
        self.busy = threading.RLock()                # quét hoặc sửa danh sách thì giữ khoá này
        self.stop, self.error = threading.Event(), None
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        self.thread.join(2)
        self.mem.close()

    # ---- tìm ----
    def guided_step(self, v, progress=None):
        with self.busy:
            self.guided = self.guided or Guided(self.sc)
            self.unknown = None
            return self.guided.feed(v, progress)

    def unknown_step(self, what, value=None, progress=None):
        with self.busy:
            if what == "chup":
                self.guided, self.unknown = None, Unknown(self.sc)
                self.unknown.start(progress)
                return None
            if not self.unknown:
                raise ToolError("Bấm Chụp lần đầu trước đã.")
            return self.unknown.step(what, value, progress)

    def found(self):
        """Các ô còn lại, để xem trước khi giữ."""
        s = self.guided or self.unknown
        return s.result() if s and s.done else []

    def reset(self):
        with self.busy:
            self.guided = self.unknown = None

    def keep(self, name, picks=None):
        with self.busy:
            c = self.found()
            if picks is not None:
                c = [x for i, x in enumerate(c) if i in set(picks)]
            if not c:
                raise ToolError("Chưa có ô nào để giữ.")
            it = Item(name, c, self.sc)
            self.items.append(it)
            self.guided = self.unknown = None
            self.save()
            return it

    # ---- sửa ----
    def follow(self, it, value=None, progress=None):
        """Bảo đảm mọi bản còn đúng chỗ. Có bản mất thì quét lại."""
        for c in it.copies:
            c.lost = not c.intact(self.sc)
        vals = [c.get(self.mem) for c in it.copies if not c.lost]
        apart = len(vals) > 1 and max(vals) - min(vals) >= 1
        if value is None and not any(c.lost for c in it.copies) and not (it.moves and apart):
            it.lost = False
            return True
        new = spot(self.sc, it.copies, value, progress)
        if value is None:                            # xác cũ của game vẫn nằm trong RAM: tin bản không dời, rồi mới tới đa số
            fixed = [c.get(self.mem) for c in it.copies if not c.lost and not c.moved]
            got = [(c, c.get(self.mem)) for c in new]
            if fixed:
                new = [c for c, v in got if abs(v - fixed[0]) < 1]
            elif it.edited is not None:
                live = [x for x in got if abs(x[1] - it.edited) >= 1]
                new = [c for c, _ in (live or got)]
        if new:
            seen = {(c.addr, c.kind) for c in new}
            new += [c for c in it.copies if not c.lost and not c.moved and (c.addr, c.kind) not in seen]
            it.copies, it.lost = new, False
            return True
        it.copies = [c for c in it.copies if not c.lost] or it.copies
        it.lost = all(c.lost for c in it.copies)
        return not it.lost

    def set(self, it, v, progress=None):
        with self.busy:
            if it.lost or not self.follow(it, progress=progress):
                raise ToolError(f"Mất dấu {it.name}. Nhập số đang hiện trong game để tìm lại.")
            before = it.value(self.sc)
            now = [(c, c.get(self.mem)) for c in it.copies]
            good = [c for c, x in now if x is not None and Unknown.sane(c.kind, np.array([x]))[0]]   # ô đã bị game lấy làm việc khác thì chừa ra
            if not [c for c in good if c.set(self.mem, v)]:
                raise ToolError("Game không cho ghi vào chỗ này.")
            it.undo, it.edited = before, v
            if it.lock:
                it.target = v
            return before

    def add(self, it, step):
        with self.busy:
            self.follow(it)
            now = it.value(self.sc)
            if now is None:
                raise ToolError(f"Mất dấu {it.name}.")
            self.set(it, now + step)
            return now + step

    def undo(self, it):
        if it.undo is None:
            raise ToolError("Chưa sửa gì để hoàn tác.")
        self.set(it, it.undo)
        it.undo = None

    def set_lock(self, it, mode):
        with self.busy:
            if mode:
                self.follow(it)
                it.target = it.value(self.sc)
                if it.target is None:
                    raise ToolError(f"Mất dấu {it.name}. Nhập số đang hiện trong game để tìm lại.")
            it.lock = mode

    def show(self, it):
        """Số để hiện lên giao diện. Mất dấu thì thỉnh thoảng tự tìm lại."""
        if not self.busy.acquire(blocking=False):
            return None
        try:
            v = it.value(self.sc)
            if v is None and not it.lost and time.time() - it.seek_at > AGAIN:
                it.seek_at = time.time()
                self.follow(it)
                v = it.value(self.sc)
                it.lost = v is None
            return v
        finally:
            self.busy.release()

    def again(self, it, value, progress=None):
        with self.busy:
            old = it.copies
            if not self.follow(it, value, progress):
                raise ToolError("Không tìm thấy. Vào hẳn màn chơi rồi thử lại, hoặc dò mới từ đầu.")
            if len(it.copies) < it.want:             # sửa thiếu bản là thành số ảo
                got, it.lost = len(it.copies), True
                it.copies = old
                raise ToolError(f"Chỉ thấy {got} trên {it.want} bản của {it.name}, sửa vậy dễ bị số ảo. Xoá rồi dò lại từ đầu nhé.")
            for c in it.copies:                      # học thêm: từ nào đổi giữa hai buổi chơi thì thôi không dùng nữa
                c.stable = c.stable & (self.sc.context(c.addr) == c.ctx)
            self.save()

    def remove(self, it):
        with self.busy:
            self.items.remove(it)
            self.save()

    # ---- khoá số ----
    def loop(self):
        while not self.stop.wait(EVERY):
            if not any(i.lock for i in self.items) or not self.busy.acquire(blocking=False):
                continue
            try:
                for it in self.items:
                    if it.lock and it.target is not None:
                        self.hold(it)
            except Exception as x:                   # game vừa tắt giữa chừng
                self.error = str(x)
            finally:
                self.busy.release()

    def hold(self, it):
        for c in it.copies:
            c.lost = not c.intact(self.sc)
        vals = [v for c in it.copies if not c.lost and (v := c.get(self.mem)) is not None]
        off = [v for v in vals if abs(v - it.target) > 1e-6]
        if (len(vals) < len(it.copies) or (off and it.moves)) and time.time() - it.seek_at > AGAIN:
            it.seek_at = time.time()
            self.follow(it)
            vals = [v for c in it.copies if (v := c.get(self.mem)) is not None and not c.lost]
            off = [v for v in vals if abs(v - it.target) > 1e-6]
        if not off or it.lost:
            return
        now = it.value(self.sc)
        if it.lock == "khong_giam" and max(off) > it.target:
            it.target = max(now, max(off)) if min(vals) >= it.target else max(off)
        for c in it.copies:
            if not c.lost:
                c.set(self.mem, it.target)
        it.edited = it.target

    # ---- công thức ----
    def pack_mask(self, ctx, stable, mods):
        """Con trỏ tới exe/dll đổi theo lần mở game, nên lưu dạng 'tên file + khoảng cách'."""
        words = [int(w) if m else None for w, m in zip(ctx, stable)]
        rel = []
        if self.mem.bits == 64:
            for i in range(0, SPAN, 2):
                if stable[i] or stable[i + 1]:
                    q = int(ctx[i]) | int(ctx[i + 1]) << 32
                    for b, n, p in mods:
                        if b <= q < b + n:
                            rel.append([i, p.replace("/", "\\").rsplit("\\", 1)[-1].lower(), q - b])
                            words[i] = words[i + 1] = None
                            break
        return {"tu": words, "dll": rel}

    def unpack_mask(self, d, mods):
        ctx, st = np.zeros(SPAN, "u4"), np.zeros(SPAN, bool)
        for i, w in enumerate(d["tu"]):
            if w is not None:
                ctx[i], st[i] = w, True
        base = {p.replace("/", "\\").rsplit("\\", 1)[-1].lower(): b for b, _, p in mods}
        for i, name, off in d["dll"]:
            if name in base:
                q = base[name] + off
                ctx[i], ctx[i + 1], st[i], st[i + 1] = q & 0xFFFFFFFF, q >> 32, True, True
        return ctx, st

    def save(self):
        if not self.store:
            return
        mods, out = self.mem.modules(), []
        for it in self.items:
            cs = []
            for c in it.copies:
                d = {"kieu": c.kind, "doi_cho": c.moved, "van": self.pack_mask(c.ctx, c.stable, mods)}
                m = next(((p.replace("/", "\\").rsplit("\\", 1)[-1].lower(), c.addr - b) for b, n, p in mods if b <= c.addr < b + n), None)
                if m:
                    d["co_dinh"] = m
                if c.via:
                    d["cha"] = {"cach": c.via.off, "van": self.pack_mask(c.via.ctx, c.via.stable, mods)}
                cs.append(d)
            out.append({"ten": it.name, "buoc": it.step, "ban": cs})
        self.store.parent.mkdir(parents=True, exist_ok=True)
        self.store.write_text(json.dumps(out, ensure_ascii=False), "utf-8")

    def load(self, progress=None):
        """Nạp công thức đã lưu, tự tìm lại từng món. Món nào không thấy thì để đó chờ nhập số."""
        if not self.store or not self.store.exists():
            return
        with self.busy:
            mods = self.mem.modules()
            base = {p.replace("/", "\\").rsplit("\\", 1)[-1].lower(): b for b, _, p in mods}
            for d in json.loads(self.store.read_text("utf-8")):
                cs = []
                for b in d["ban"]:
                    ctx, st = self.unpack_mask(b["van"], mods)
                    c = Copy(0, b["kieu"], ctx, st, b["doi_cho"])
                    if b.get("co_dinh") and b["co_dinh"][0] in base:
                        c.addr = base[b["co_dinh"][0]] + b["co_dinh"][1]
                    if b.get("cha"):
                        c.via = Via(0, b["cha"]["cach"], *self.unpack_mask(b["cha"]["van"], mods))
                    cs.append(c)
                it = Item(d["ten"], cs, self.sc)
                it.step = d.get("buoc", 0)
                self.items.append(it)
                self.seek(it, progress)

    def seek(self, it, progress=None):
        fixed = [c for c in it.copies if c.addr and not c.via and c.get(self.mem) is not None]
        new = spot(self.sc, it.copies, None, progress)
        vals = [c.get(self.mem) for c in new]
        if len(new) >= it.want and max(vals) - min(vals) < 1:   # đủ bản và cùng một số mới tin
            it.copies, it.lost = new, False
        elif len(fixed) == len(it.copies):           # mọi bản đều nằm chỗ cố định trong exe/dll
            it.copies, it.lost = fixed, False
        else:
            it.lost = True
        for c in it.copies:
            c.lost = it.lost
