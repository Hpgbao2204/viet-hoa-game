"""Tìm, sao lưu và sửa file save."""
import base64
import gzip
import json
import os
import re
import struct
import time
import zipfile
import zlib
from pathlib import Path

from ..core import ToolError
from . import lz

BIG = 64 << 20
JUNK = re.compile(r"(\.log|\.dmp|\.png|\.jpg|\.bundle|\.dll|\.exe|\.mp4)$|player-prev|crashes|shader|analytics|"
                  r"(^|[\\/])(unity|webcache|webcache_\d+|logs?|gpucache|cache|code cache|crashreportclient|config)[\\/]", re.I)


def norm(s):
    return re.sub(r"[^0-9a-z\u0100-\uffff]", "", str(s).lower())


def env(k):
    return Path(os.environ[k]) if os.environ.get(k) else None


def roots(game, appid=None, name=""):
    """[(tên, thư mục)] những chỗ có thể chứa save của game."""
    game, home, out = Path(game), Path.home(), []
    names = {norm(x) for x in (name, game.name) if len(norm(x)) > 3}

    def add(label, p):
        if p and p.is_dir() and all(p != q for _, q in out) and any(x.is_file() for x in p.rglob("*")):
            out.append((label, p))

    for info in game.glob("*_Data/app.info"):
        c = info.read_text("utf-8-sig", "ignore").splitlines()
        if len(c) > 1:
            add("Save", home / "AppData/LocalLow" / c[0].strip() / c[1].strip())
            names.add(norm(c[1]))
    for paks in game.glob("*/Content/Paks"):
        proj = paks.parts[-3]
        for base in (env("LOCALAPPDATA"), game):
            add("Save", base and base / proj / "Saved/SaveGames")
    for sub in ("www/save", "save", "saves", "game/saves", "Saves", "SaveData", "savedata"):
        add("Save trong thư mục game", game / sub)
    docs = home / "Documents"
    for base in (env("APPDATA"), env("LOCALAPPDATA"), home / "AppData/LocalLow", docs, docs / "My Games", home / "Saved Games",
                 env("APPDATA") and env("APPDATA") / "Godot/app_userdata", env("APPDATA") and env("APPDATA") / "LOVE",
                 env("APPDATA") and env("APPDATA") / "RenPy"):
        if not base or not base.is_dir():
            continue
        for d in base.iterdir():
            try:
                if d.is_dir() and norm(d.name) in names:
                    add(base.name, d)
                elif d.is_dir() and base.name in ("LocalLow", "Local", "Roaming"):
                    for e in d.iterdir():
                        if e.is_dir() and norm(e.name) in names:
                            add(base.name, e)
            except OSError:
                pass
    if appid:
        from ..steam import _roots
        for r in _roots():
            for d in (r / "userdata").glob(f"*/{appid}"):
                add("Steam Cloud", d / "remote")
    return out


def files(rs):
    """[(gốc thứ mấy, đường dẫn trong gốc, cỡ, lúc sửa)], mới nhất đứng trước."""
    out = []
    for n, (_, r) in enumerate(rs):
        for p in r.rglob("*"):
            rel = p.relative_to(r).as_posix()
            if p.is_file() and not JUNK.search(rel):
                s = p.stat()
                if 0 < s.st_size < BIG:
                    out.append((n, rel, s.st_size, s.st_mtime))
    return sorted(out, key=lambda x: -x[3])[:300]


# ---- PlayerPrefs: Unity cất trong registry ----
def prefs_key(game):
    for info in Path(game).glob("*_Data/app.info"):
        c = info.read_text("utf-8-sig", "ignore").splitlines()
        if len(c) > 1:
            return f"Software\\{c[0].strip()}\\{c[1].strip()}"
    return None


def prefs(game):
    try:
        import winreg
        out = []
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, prefs_key(game) or "?") as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                n, v, t = winreg.EnumValue(k, i)
                out.append([n, base64.b64encode(v).decode() if isinstance(v, bytes) else v, t])
        return out
    except (ImportError, OSError):
        return []


def put_prefs(game, rows):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, prefs_key(game)) as k:
        for n, v, t in rows:
            winreg.SetValueEx(k, n, 0, t, base64.b64decode(v) if t == 3 else v)


# ---- sao lưu ----
def backup(rs, folder, game=None, note=""):
    fs = files(rs)
    pp = prefs(game) if game else []
    if not fs and not pp:
        raise ToolError("Chưa thấy file save nào. Vào game chơi rồi lưu một lần đã.")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    p, i = folder / f"{stamp}.zip", 1
    while p.exists():
        i += 1
        p = folder / f"{stamp}_{i}.zip"
    tmp = p.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for n, rel, *_ in fs:
            z.write(rs[n][1] / rel, f"{n}/{rel}")
        z.writestr("thong_tin.json", json.dumps({"goc": [str(r) for _, r in rs], "prefs": pp, "ghi_chu": note}, ensure_ascii=False))
    tmp.replace(p)
    return p


def backups(folder):
    out = []
    for p in sorted(Path(folder).glob("*.zip"), reverse=True):
        try:
            with zipfile.ZipFile(p) as z:
                d = json.loads(z.read("thong_tin.json"))
                out.append({"file": p.name, "note": d.get("ghi_chu", ""), "count": len(z.namelist()) - 1, "time": p.stat().st_mtime})
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            pass
    return out


def restore(path, rs, folder, game=None):
    """Trả save về bản sao lưu. Save hiện tại được cất lại trước."""
    ok = {str(r): r for _, r in rs}
    with zipfile.ZipFile(path) as z:
        info = json.loads(z.read("thong_tin.json"))
        todo = []
        for n in z.namelist():
            head, _, rel = n.partition("/")
            if not head.isdigit() or int(head) >= len(info["goc"]):
                continue
            base = ok.get(info["goc"][int(head)])
            if not base:
                raise ToolError(f"Thư mục save cũ không còn: {info['goc'][int(head)]}")
            dst = (base / rel).resolve()
            if base.resolve() not in dst.parents:
                raise ToolError("File sao lưu có đường dẫn lạ, không dùng.")
            todo.append((dst, z.read(n)))
        backup(rs, folder, game, "tự cất trước khi trả về")
        for dst, data in todo:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
        if game and info.get("prefs"):
            put_prefs(game, info["prefs"])
    return len(todo)


# ---- mở lớp vỏ của file save ----
def _raw_deflate(b):
    c = zlib.compressobj(6, zlib.DEFLATED, -15)
    return c.compress(b) + c.flush()


def _inflate(b, w):
    d = zlib.decompressobj(w)
    out = d.decompress(b, BIG * 4)
    if not d.eof or d.unused_data.strip(b"\0"):
        raise ValueError
    return out


def _b64(b):
    if len(b) < 16 or not re.fullmatch(rb"[A-Za-z0-9+/\s]+=*\s*", b):
        raise ValueError
    return base64.b64decode(b"".join(b.split()), validate=True)


SHELLS = {                                           # tên: (mở, đóng)
    "gzip": (lambda b: gzip.decompress(b), lambda b: gzip.compress(b, mtime=0)),
    "zlib": (lambda b: _inflate(b, 15), lambda b: zlib.compress(b)),
    "deflate": (lambda b: _inflate(b, -15), _raw_deflate),
    "rpgmaker-mv": (lambda b: lz.decompress(b.decode("ascii")).encode(), lambda b: lz.compress(b.decode()).encode()),
    "rpgmaker-mz": (lambda b: _inflate(b.decode("utf-8").encode("latin-1"), 15), lambda b: zlib.compress(b, 1).decode("latin-1").encode()),
    "base64": (_b64, lambda b: base64.b64encode(b)),
}


def texty(b):
    try:
        s = b.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    return bool(s.strip()) and sum(c < " " and c not in "\r\n\t" for c in s[:4000]) <= len(s[:4000]) // 100


def useful(b):
    if re.fullmatch(rb"[A-Za-z0-9+/\s]+=*\s*", b[:4000]) and b"=" not in b.rstrip(b"=\r\n ")[:4000]:
        return False                                 # chỉ là base64
    return b[:4] == b"GVAS" or b"IntProperty\0" in b or (texty(b) and bool(re.search(rb"[{=:<]", b[:4000])))


def peel(b, depth=0):
    """Bóc các lớp nén, base64 bên ngoài. Trả về (ruột, [tên lớp])."""
    if useful(b):
        return b, []
    if depth < 3:
        for name, (op, _) in SHELLS.items():
            try:
                inner, more = peel(op(b), depth + 1)
                return inner, [name] + more
            except Exception:
                continue
    raise ToolError("File này bị mã hoá hoặc là dạng riêng của game, tool không đọc được. Dùng cách sửa trong RAM nhé.")


TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?![\w.])|[A-Za-z_][\w.]*|[{}\[\]:=,]')
PLAIN = re.compile(r'([\w .\-/]{1,80}?)"?\s*[=:>]\s*"?(-?\d+(?:\.\d+)?)(?=["<\s,;]|$)', re.M)


def leaves(b):
    """[(đường dẫn, giá trị dạng chữ, đầu, cuối, kiểu)]"""
    if b[:4] == b"GVAS" or b"IntProperty\0" in b:
        out = []
        for m in re.finditer(rb"(?:Int|Float|Double|Int64|UInt32)Property\0", b):
            t = m[0][:-1].decode()
            f = {"IntProperty": "<i", "FloatProperty": "<f", "DoubleProperty": "<d", "Int64Property": "<q", "UInt32Property": "<I"}[t]
            n, e, a = struct.calcsize(f), m.end(), m.start() - 4
            if b[e:e + 8] not in (struct.pack("<ii", n, 0), struct.pack("<ii", 0, n)) or len(b) < e + 9 + n:
                continue
            name = re.search(rb"([^\0]{1,120})\0$", b[max(0, a - 124):a])
            v = struct.unpack_from(f, b, e + 9)[0]
            out.append((name[1].decode("utf-8", "replace") if name else "?", f"{v:.7g}" if f in ("<f", "<d") else str(v), e + 9, e + 9 + n, f))
        return out
    s, out = b.decode("utf-8-sig"), []
    ini = re.match(r"\s*\[[^\[\]{}\"\n]*[A-Za-z][^\[\]{}\"\n]*\]\s*\n", s)
    if not ini and s.lstrip()[:1] in "{[" or re.match(r"\s*(return|local|\w+\s*=)\s*\{", s):
        stack, key, prev = [], None, None            # stack: [tên, thứ tự]
        toks = list(TOKEN.finditer(s))
        for i, m in enumerate(toks):
            t, nxt = m[0], toks[i + 1][0] if i + 1 < len(toks) else ""
            if t == "[" and nxt[:1] in "\"'-0123456789" and i + 3 < len(toks) and toks[i + 2][0] == "]" and toks[i + 3][0] == "=":
                key, prev = toks[i + 1][0].strip("\"'"), "khoa"     # Lua: ["ten"]=
            elif prev == "khoa":
                prev = "=" if t == "=" else "khoa"
            elif t in "{[":
                stack.append([key if key is not None else str(stack[-1][1]) if stack else None, 0])
                key, prev = None, t
            elif t in "}]":
                if stack:
                    stack.pop()
                key, prev = None, t
            elif t == ",":
                if stack:
                    stack[-1][1] += 1
                key, prev = None, t
            elif t in ":=":
                prev = t
            elif nxt in (":", "=") and prev != "=" and prev != ":":
                key = t.strip("\"'")
            elif re.fullmatch(r"-?\d.*|true|false", t):
                path = [str(k) if k is not None else "" for k, _ in stack] + [key if key is not None else str(stack[-1][1]) if stack else ""]
                out.append((".".join(x for x in path if x), t, m.start(), m.end(), "chu"))
        return out
    return [(m[1].strip(' "'), m[2], m.start(2), m.end(2), "chu") for m in PLAIN.finditer(s)]


def read(path):
    data = Path(path).read_bytes()
    inner, shells = peel(data)
    return inner, shells, leaves(inner)


def edit(path, changes):
    """changes: {thứ tự: giá trị mới}. Chỉ thay đúng con số, giữ nguyên mọi thứ khác."""
    path = Path(path)
    inner, shells, rows = read(path)
    bin_ = rows and rows[0][4] != "chu"
    body, bom = inner if bin_ else inner.decode("utf-8-sig"), inner[:3] == b"\xef\xbb\xbf" and not bin_
    for i in sorted(changes, reverse=True):
        name, old, a, e, kind = rows[i]
        v = str(changes[i]).strip()
        if old in ("true", "false"):
            if v not in ("true", "false"):
                raise ToolError(f"{name} chỉ nhận true hoặc false.")
        elif not re.fullmatch(r"-?\d+(\.\d+)?", v):
            raise ToolError(f"{name} phải là số.")
        elif "." in v and re.fullmatch(r"-?\d+", old) and kind in ("chu", "<i", "<q", "<I"):
            raise ToolError(f"{name} là số nguyên, đừng nhập phần lẻ.")
        try:
            new = v if kind == "chu" else struct.pack(kind, float(v) if kind in ("<f", "<d") else int(v))
        except struct.error:
            raise ToolError(f"Số cho {name} lớn quá, game không chứa nổi.")
        body = body[:a] + new + body[e:]
    body = body if bin_ else (b"\xef\xbb\xbf" if bom else b"") + body.encode()
    out = body
    for s in reversed(shells):
        out = SHELLS[s][1](out)
    if peel(out)[0] != body:
        raise ToolError("Đóng gói lại file save không khớp, tool không ghi.")
    tmp = path.with_name(path.name + ".viethoa")
    tmp.write_bytes(out)
    os.replace(tmp, path)
    return len(changes)
