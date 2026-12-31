"""Dự án dịch: xuất chữ, nhập bản dịch, cài vào game, gỡ ra."""
import hashlib
import json
import re
import shutil
import sys
import tempfile
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

VI = "ăâđêôơưáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ"
VI += VI.upper()


class Locked(Exception):
    """Game mã hoá hoặc khoá dữ liệu: tool dừng, không phá khoá."""
    engine = None


class ToolError(Exception):
    pass


@dataclass
class Entry:
    key: str
    text: str
    note: str = ""


@dataclass
class FontInfo:
    name: str
    kind: str
    missing: int
    can_fix: bool = True


def base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def slug(name):
    s = unicodedata.normalize("NFKD", name)
    s = re.sub(r"[^\w-]+", "-", s).strip("-").lower()
    return s or "game"


def worth(text):
    """Chuỗi có đáng dịch không (phải còn chữ cái sau khi bỏ hết mã)."""
    return bool(re.search(r"[^\W\d_]{2,}", TOKEN.sub(" ", text)))


# ---------------------------------------------------------------- mã trong câu
TOKEN = re.compile(
    r"\{[^{}]*\}|<[^<>\n]+>|\[/?[\w=#:.,-]+\]|#\w+#|![A-Z]!"
    r"|%[-+0-9.]*[sdifgxX]|&\w+;|\\[A-Za-z]+\[\w*\]|\$\w+\$"
)


def tokens(s):
    return Counter(TOKEN.findall(s))


def check(src, dst):
    if not dst.strip():
        return "bỏ trống"
    a, b = tokens(src), tokens(dst)
    if a != b:
        lost = list((a - b).elements())
        extra = list((b - a).elements())
        return "; ".join(
            x for x in (
                "thiếu mã " + " ".join(lost) if lost else "",
                "thừa mã " + " ".join(extra) if extra else "",
            ) if x
        )
    return None


def enc(s):
    return s.replace("\\", "\\\\").replace("\r", "\\r").replace("\n", "\\n")


def dec(s):
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "r": "\r"}.get(m[1], m[1] if m[1] == "\\" else m[0]), s)


GUIDE = """HƯỚNG DẪN DỊCH (gửi file này cùng các file phan_*.txt cho Claude)

Game: {game}
Dịch sang tiếng Việt tự nhiên, hợp với người chơi, không dịch từng chữ.

Quy tắc:
1. Mỗi dòng là  MÃ|câu gốc . Trả về đúng dạng  MÃ|câu tiếng Việt , mỗi mã một dòng.
2. Giữ nguyên mọi mã: {{...}} <...> [...] #1# %s !D! và \\n (xuống dòng).
   Được đổi vị trí mã trong câu, không được thêm hay bớt.
3. Giữ tên nhân vật. Từ khoá của game phải dịch giống nhau ở mọi chỗ.
4. Câu tiếng Việt nên dài gần bằng câu gốc để không tràn khung.
5. Dùng dấu tiếng Việt dạng thường (Unicode dựng sẵn).

Lưu kết quả thành file .txt rồi bỏ vào thư mục da_dich.
"""


class Project:
    def __init__(self, game_dir, home=None):
        self.game = Path(game_dir).resolve()
        if not self.game.is_dir():
            raise ToolError(f"Không thấy thư mục: {game_dir}")
        self.dir = Path(home or base_dir() / "projects") / slug(self.game.name)
        self.todo = self.dir / "can_dich"
        self.done = self.dir / "da_dich"
        self.meta = self.dir / "project.json"
        self.state = self.dir / "cai_dat.json"
        self.live = self.dir / "gan_vao_game.json"

    # ---- xuất
    def export(self, engine, lang, log=print, chunk=24000):
        entries = [e for e in engine.extract(lang) if worth(e.text)]
        if not entries:
            raise ToolError("Không tìm thấy câu nào để dịch.")
        # Mã câu chỉ thêm chứ không đánh số lại, nên bản dịch cũ vẫn khớp khi game cập nhật.
        old = json.loads(self.meta.read_text("utf-8")) if self.meta.exists() else {}
        units = old.get("units", []) if old.get("engine") == engine.id else []
        keys = old.get("keys", {}) if engine.id == "unity-live" and units else {}
        index = {t: i for i, t in enumerate(units)}
        for e in entries:
            if e.text not in index:
                index[e.text] = len(units)
                units.append(e.text)
        keys = {**keys, **{e.key: index[e.text] for e in entries}}
        for d in (self.todo, self.done):
            d.mkdir(parents=True, exist_ok=True)
        self.meta.write_text(json.dumps({
            "game": str(self.game), "engine": engine.id, "lang": lang, "units": units, "keys": keys,
        }, ensure_ascii=False), "utf-8")
        have = self._done(units)[0]
        left = [i for i in sorted(set(keys.values())) if i not in have]
        for f in self.todo.glob("phan_*.txt"):
            f.write_text("", "utf-8")
            try:
                f.unlink()
            except OSError:
                pass
        if not left:
            log(f"{len(keys)} câu, đã dịch hết rồi.")
            return units
        parts, cur, size = [], [], 0
        for i in left:
            line = f"T{i:05d}|{enc(units[i])}"
            if cur and size + len(line) > chunk:
                parts.append(cur)
                cur, size = [], 0
            cur.append(line)
            size += len(line) + 1
        parts.append(cur)
        for n, p in enumerate(parts, 1):
            (self.todo / f"phan_{n:03d}.txt").write_text("\n".join(p) + "\n", "utf-8")
        (self.todo / "HUONG_DAN.txt").write_text(GUIDE.format(game=self.game.name), "utf-8")
        log(f"{len(keys)} câu, cần dịch {len(left)}, chia {len(parts)} file")
        log(f"File cần dịch: {self.todo}")
        return units

    def load(self):
        if not self.meta.exists():
            raise ToolError("Chưa xuất chữ cho game này.")
        return json.loads(self.meta.read_text("utf-8"))

    # ---- nhập
    def _done(self, units):
        got, bad = {}, []
        for f in sorted(self.done.glob("*.txt")):
            for line in f.read_text("utf-8-sig").splitlines():
                m = re.match(r"\s*T(\d+)\|(.*)$", line)
                if not m:
                    continue
                i = int(m[1])
                if i >= len(units):
                    bad.append(f"T{i:05d}: mã không tồn tại")
                    continue
                text = unicodedata.normalize("NFC", dec(m[2]))
                err = check(units[i], text)
                if err:
                    bad.append(f"T{i:05d}: {err}\n    gốc : {enc(units[i])}\n    dịch: {enc(text)}")
                    got.pop(i, None)
                else:
                    got[i] = text
        return got, bad

    def read_done(self, log=print):
        meta = self.load()
        units = meta["units"]
        got, bad = self._done(units)
        report = self.dir / "loi.txt"
        report.write_text("\n".join(bad) or "Không có lỗi.\n", "utf-8")
        total = len(set(meta["keys"].values()))
        log(f"Đã dịch {len(got)}/{total} câu, lỗi {len(bad)} (xem {report.name})")
        return meta, {k: got[i] for k, i in meta["keys"].items() if i in got}, bad

    # ---- cài / gỡ
    def installed(self):
        return json.loads(self.state.read_text("utf-8")) if self.state.exists() else {}

    def install(self, engine, slot=None, fix_fonts=True, log=print):
        self.uninstall(log, quiet=True)
        meta, tr, _ = self.read_done(log)
        if not tr:
            raise ToolError(f"Chưa có bản dịch nào trong {self.done}")
        backup = self.dir / "backup"
        shutil.rmtree(self.dir / "_tam", ignore_errors=True)    # rác của bản cũ
        with tempfile.TemporaryDirectory(prefix="viethoa-", ignore_cleanup_errors=True) as tmp:
            self._install(engine, Path(tmp), backup, tr, meta["lang"], slot, fix_fonts, log)

    def _install(self, engine, stage, backup, tr, lang, slot, fix_fonts, log):
        engine.build(tr, lang, slot or lang, stage, fix_fonts, log)
        files = {}
        rels = [p.relative_to(stage) for p in stage.rglob("*") if p.is_file()]
        for rel in rels:
            old = self.game / rel
            if old.exists():
                dst = backup / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(old, dst)
                if sha(dst) != sha(old):
                    raise ToolError(f"Sao lưu hỏng: {rel}")
            files[rel.as_posix()] = {"new": not old.exists(), "sha": sha(stage / rel),
                                     "goc": sha(old) if old.exists() else None}
        self.state.write_text(json.dumps(files, indent=1), "utf-8")
        for rel in rels:
            dst = self.game / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(stage / rel, dst)
        log(f"Đã cài {len(files)} file. Bản gốc nằm ở {backup}")

    def uninstall(self, log=print, quiet=False):
        files = self.installed()
        if not files:
            if not quiet:
                log("Game này chưa cài bản dịch.")
            return
        for rel, info in files.items():
            cur, bak = self.game / rel, self.dir / "backup" / rel
            now = sha(cur) if cur.exists() else None
            if now is not None and now == info.get("goc"):
                continue
            if now is not None and now != info["sha"]:
                # Steam đã cập nhật file này: giữ bản mới của game
                log(f"Bỏ qua {rel}: file đã bị game/Steam thay đổi. Bản gốc cũ: {bak}")
                continue
            if info["new"]:
                cur.unlink(missing_ok=True)
            elif bak.exists():
                shutil.copyfile(bak, cur)
        self.state.write_text("{}", "utf-8")
        if not quiet:
            log("Đã trả game về bản gốc.")
