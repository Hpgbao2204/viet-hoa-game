"""Unity: Unity Localization, I2 Localization, TextAsset CSV/JSON; vá font TextMeshPro và TTF."""
import base64
import csv
import io
import json
import math
import re
from pathlib import Path

import UnityPy
import UnityPy.helpers.TypeTreeHelper as _tth
from fsspec.implementations.local import LocalFileSystem
from UnityPy.helpers.ResourceReader import get_resource_data

from .. import fonts, marks
from ..core import Entry
from . import Engine, FontInfo, Locked, worth
from .textfiles import csv_langs, json_get, json_set

_tth.read_typetree_boost = None     # phần C hay làm sập Python khi gặp dữ liệu có tham chiếu

LOCNAME = re.compile(r"locali[sz]|translat|language|string|^text|dialog|i18n|lang", re.I)
RASTER, SMOOTH = (4118, 4122), (4117, 4121)


class _ReadAll(LocalFileSystem):
    """Đọc hết vào bộ nhớ rồi đóng file ngay, để Windows không khoá file của game."""

    cachable = False

    def open(self, path, mode="rb", **kw):
        if mode != "rb":
            return super().open(path, mode, **kw)
        with open(self._strip_protocol(path), "rb") as f:
            return io.BytesIO(f.read())


class Unity(Engine):
    id, name = "unity", "Unity"

    @classmethod
    def detect(cls, root):
        data = next((d for d in root.glob("*_Data") if d.is_dir()), None)
        if not data or not any((data / f).exists() for f in ("globalgamemanagers", "data.unity3d", "mainData")):
            return None
        e = cls(root)
        e.data = data
        e.il2cpp = (root / "GameAssembly.dll").exists()
        e.version = e._version()
        e.name = f"Unity {e.version} ({'IL2CPP' if e.il2cpp else 'Mono'})"
        e._gen, e._scan, e.locked = None, None, 0
        return e

    def _version(self):
        for f in ("globalgamemanagers", "data.unity3d", "mainData"):
            if (self.data / f).exists():
                with open(self.data / f, "rb") as h:
                    m = re.search(rb"(\d+\.\d+\.\d+[abfp]\d+)", h.read(4096))
                return m[1].decode() if m else "?"

    # ---- đọc file
    def _generator(self):
        if self._gen is None:
            self._gen = False
            try:
                from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator
                g = TypeTreeGenerator(self.version)
                if self.il2cpp:
                    g.load_il2cpp((self.root / "GameAssembly.dll").read_bytes(),
                                  next(self.data.glob("il2cpp_data/Metadata/global-metadata.dat")).read_bytes())
                else:
                    g.load_local_dll_folder(str(self.data / "Managed"))
                self._gen = g
            except Exception as x:
                self.gen_error = x
        return self._gen

    def _open(self, rel):
        env = UnityPy.load(str(self.root / rel), fs=_ReadAll())
        if g := self._generator():
            env.typetree_generator = g
        return env

    def _files(self):
        r = [p for p in self.data.iterdir() if p.is_file() and
             (p.suffix in (".assets", ".unity3d") or re.fullmatch(r"level\d+|globalgamemanagers", p.name))]
        sa = self.data / "StreamingAssets"
        if sa.exists():
            for p in sa.rglob("*"):
                if p.is_file() and p.suffix.lower() in (".bundle", ".unity3d", ".ab", ".assetbundle", "") and p.stat().st_size > 64:
                    with open(p, "rb") as f:
                        h = f.read(256)
                    if h.startswith((b"UnityFS", b"UnityWeb", b"UnityRaw")):
                        r.append(p)
                    elif p.suffix.lower() == ".bundle":
                        self.locked += 1
        return [p.relative_to(self.root).as_posix() for p in sorted(r)]

    @staticmethod
    def _class(o):
        """Tên lớp script của MonoBehaviour, đoán nhanh từ type tree nếu có."""
        node = o.serialized_type.node if o.serialized_type else None
        if node:
            f = {c.m_Name for c in node.m_Children}
            if "m_TableData" in f and "m_LocaleId" in f:
                return "StringTable"
            if "m_AtlasPopulationMode" in f and "m_CharacterTable" in f:
                return "TMP_FontAsset"
            if "mSource" in f:
                return "LanguageSourceAsset"
            return ""
        try:
            head = o.parse_monobehaviour_head()
            return head.m_Script.deref_parse_as_object().m_ClassName if head.m_Script else ""
        except Exception:
            return ""

    def _tree(self, o):
        return o.read_typetree(check_read=False)

    def scan(self):
        """Một lượt quét toàn bộ, ghi nhớ vật thể nào ở file nào."""
        if self._scan is not None:
            return self._scan
        s = {"table": [], "i2": [], "text": [], "tmp": [], "font": []}
        for rel in self._files():
            try:
                env = self._open(rel)
                objs = env.objects
            except Exception:
                continue
            for o in objs:
                t = o.type.name
                try:
                    if t == "MonoBehaviour":
                        c = self._class(o)
                        if c == "StringTable":
                            d = self._tree(o)
                            s["table"].append((rel, o.path_id, d["m_LocaleId"]["m_Code"], d))
                        elif c in ("TMP_FontAsset", "FontAsset"):
                            s["tmp"].append((rel, o.path_id, self._tree(o)))
                        elif c == "LanguageSourceAsset":
                            s["i2"].append((rel, o.path_id, self._tree(o)))
                    elif t == "Font":
                        d = o.read_typetree()
                        if d.get("m_FontData"):
                            s["font"].append((rel, o.path_id, d["m_Name"], _bytes(d["m_FontData"])))
                    elif t == "TextAsset":
                        d = o.read()
                        x = d.m_Script
                        if 20 < len(x) < 20_000_000 and LOCNAME.search(d.m_Name):
                            s["text"].append((rel, o.path_id, d.m_Name, x))
                except Exception:
                    continue
        if self.locked and not (s["table"] or s["i2"] or s["text"]):
            raise Locked(f"{self.locked} file bundle của game này bị khoá.")
        self._scan = s
        return s

    # ---- ngôn ngữ
    def _i2_langs(self, d):
        return [x["Code"] or x["Name"] for x in d["mSource"]["mLanguages"]]

    def _text_kind(self, name, x):
        """('csv', {mã: cột}, hàng) hoặc ('json', mã, dữ liệu)."""
        x = x.lstrip("\ufeff")
        if x[:1] in "{[":
            try:
                return "json", _name_lang(name), json.loads(x)
            except ValueError:
                return None
        for sep in ("\t", ",", ";"):
            rows = list(csv.reader(io.StringIO(x), delimiter=sep))
            if len(rows) > 3 and len(rows[0]) > 1:
                cols = csv_langs(rows[0])
                if cols:
                    return "csv", cols, (rows, sep)
        return None

    def langs(self):
        s, r = self.scan(), {}
        add = lambda k, n: r.__setitem__(k, r.get(k, 0) + n)
        for *_, code, d in s["table"]:
            add(code, len(d["m_TableData"]))
        for _, _, d in s["i2"]:
            for i, code in enumerate(self._i2_langs(d)):
                add(code, sum(1 for t in d["mSource"]["mTerms"] if i < len(t["Languages"]) and t["Languages"][i]))
        for _, _, name, x in s["text"]:
            k = self._text_kind(name, x)
            if k and k[0] == "csv":
                for code, c in k[1].items():
                    add(code, sum(1 for row in k[2][0][1:] if c < len(row) and row[c]))
            elif k:
                add(k[1], len(json_get(k[2])))
        return r

    def extract(self, lang):
        s, out = self.scan(), []
        for _, _, code, d in s["table"]:
            if code == lang:
                sid = d["m_SharedData"]["m_PathID"]
                out += [Entry(f"table|{sid}|{x['m_Id']}", x["m_Localized"], d["m_Name"]) for x in d["m_TableData"]]
        for rel, pid, d in s["i2"]:
            L = self._i2_langs(d)
            if lang in L:
                i = L.index(lang)
                out += [Entry(f"i2|{rel}|{pid}|{t['Term']}", t["Languages"][i]) for t in d["mSource"]["mTerms"]
                        if i < len(t["Languages"]) and not t["Languages"][i].startswith("i2asset://")]
        for rel, pid, name, x in s["text"]:
            k = self._text_kind(name, x)
            if k and k[0] == "csv" and lang in k[1]:
                c = k[1][lang]
                out += [Entry(f"text|{rel}|{pid}|{n}", row[c]) for n, row in enumerate(k[2][0]) if n and c < len(row)]
            elif k and k[0] == "json" and k[1] == lang:
                out += [Entry(f"text|{rel}|{pid}|{p}", v) for p, v in json_get(k[2])]
        return out

    def fonts(self):
        s, r = self.scan(), []
        for rel, _, d in s["tmp"]:
            ch = {c["m_Unicode"] for c in d["m_CharacterTable"]}
            if any(ord(c) in ch for c in "Aa"):
                r.append(FontInfo(d["m_Name"], "TextMeshPro", len(fonts.missing_in(ch))))
        for rel, _, name, data in s["font"]:
            try:
                r.append(FontInfo(name, "ttf", len(fonts.missing(data)), data[:4] != b"OTTO"))
            except Exception:
                pass
        return r

    def notes(self):
        r = []
        if self.locked:
            r.append(f"{self.locked} file bundle bị khoá, tool không đụng tới.")
        if self._generator() is False:
            r.append(f"Không đọc được cấu trúc script ({self.gen_error}): font TextMeshPro và I2 có thể bị sót.")
        if (self.data / "StreamingAssets/aa/catalog.bin").exists():
            r.append("Game dùng catalog.bin: nếu game có kiểm tra CRC thì bundle đã sửa có thể không nạp được.")
        return r

    # ---- ghi
    def build(self, tr, lang, slot, out, fix_fonts, log):
        s, jobs = self.scan(), {}
        job = lambda rel, pid, fn: jobs.setdefault(rel, {}).__setitem__(pid, fn)
        for rel, pid, code, d in s["table"]:
            if code == slot:
                job(rel, pid, lambda o, env, d=d: self._put_table(o, d, tr))
        for rel, pid, d in s["i2"]:
            if slot in self._i2_langs(d):
                job(rel, pid, lambda o, env, d=d, rel=rel: self._put_i2(o, d, tr, rel, slot))
        for rel, pid, name, x in s["text"]:
            k = self._text_kind(name, x)
            if k and any(e.startswith(f"text|{rel}|{pid}|") for e in tr):
                job(rel, pid, lambda o, env, k=k, rel=rel: self._put_text(o, k, tr, rel, slot))
        if fix_fonts:
            for rel, pid, d in s["tmp"]:
                job(rel, pid, lambda o, env, d=d: self._put_tmp(o, d, env, log))
            for rel, pid, name, data in s["font"]:
                job(rel, pid, lambda o, env, data=data, name=name: self._put_font(o, data, name, log))
        bundles = False
        for rel, todo in jobs.items():
            env = self._open(rel)
            changed = [fn(o, env) for o in env.objects if (fn := todo.get(o.path_id)) and o.type.name != "Texture2D"]
            if not any(changed):
                continue
            f = env.file
            is_bundle = type(f).__name__ == "BundleFile"
            bundles |= is_bundle
            self.save(out, rel, f.save(packer="lz4") if is_bundle else f.save())
        if bundles:
            self._fix_catalog(out, log)

    def _put_table(self, o, d, tr):
        sid, n = d["m_SharedData"]["m_PathID"], 0
        for x in d["m_TableData"]:
            v = tr.get(f"table|{sid}|{x['m_Id']}")
            if v is not None:
                x["m_Localized"], n = v, n + 1
        if n:
            o.save_typetree(d)
        return n

    def _put_i2(self, o, d, tr, rel, slot):
        i, n = self._i2_langs(d).index(slot), 0
        for t in d["mSource"]["mTerms"]:
            v = tr.get(f"i2|{rel}|{o.path_id}|{t['Term']}")
            if v is not None and i < len(t["Languages"]):
                t["Languages"][i], n = v, n + 1
        if n:
            o.save_typetree(d)
        return n

    def _put_text(self, o, k, tr, rel, slot):
        pre = f"text|{rel}|{o.path_id}|"
        mine = {e[len(pre):]: v for e, v in tr.items() if e.startswith(pre)}
        d = o.read()
        bom = "\ufeff" if d.m_Script.startswith("\ufeff") else ""
        if k[0] == "csv":
            rows, sep = k[2]
            for n, v in mine.items():
                rows[int(n)][k[1][slot]] = v
            buf = io.StringIO()
            csv.writer(buf, delimiter=sep, lineterminator="\r\n" if "\r\n" in d.m_Script else "\n").writerows(rows)
            d.m_Script = bom + buf.getvalue()
        else:
            json_set(k[2], mine)
            d.m_Script = bom + json.dumps(k[2], ensure_ascii=False, indent=2)
        d.save()
        return len(mine)

    def _put_font(self, o, data, name, log):
        try:
            new, n = fonts.patch(data)
        except Exception as x:
            log(f"Font {name}: bỏ qua ({x})")
            return 0
        if n:
            d = o.read_typetree()
            d["m_FontData"] = [b - 256 if b > 127 else b for b in new] if d["m_FontData"] and isinstance(d["m_FontData"][0], int) and min(d["m_FontData"]) < 0 else list(new)
            o.save_typetree(d)
            log(f"Font {name}: thêm {n} chữ")
        return n

    def _put_tmp(self, o, d, env, log):
        """Vẽ thêm chữ vào atlas của TMP_FontAsset, chừa phần ảnh cũ nguyên vẹn."""
        if d.get("m_AtlasPopulationMode") == 1 and d.get("m_SourceFontFile", {}).get("m_PathID"):
            return 0                    # font động: đã có file TTF nguồn lo
        ch = {c["m_Unicode"]: c for c in d["m_CharacterTable"]}
        need = fonts.missing_in(ch)
        if not need or ord("A") not in ch or not d["m_AtlasTextures"]:
            return 0
        ref = d["m_AtlasTextures"][0]
        tex = next((t for t in o.assets_file.objects.values() if t.path_id == ref["m_PathID"]), None) if ref["m_FileID"] == 0 else None
        if not tex:
            log(f"Font {d['m_Name']}: ảnh nằm ở file khác, bỏ qua")
            return 0
        td = tex.read_typetree()
        W, H = td["m_Width"], td["m_Height"]
        raw = bytes(td["image data"]) if len(td["image data"]) else b""
        st = td.get("m_StreamData") or {}
        if not raw and st.get("path"):
            p = self.data / st["path"]
            if p.exists():
                with open(p, "rb") as f:
                    f.seek(st["offset"])
                    raw = f.read(st["size"])
            else:
                raw = get_resource_data(st["path"], o.assets_file, st["offset"], st["size"])
        if td["m_TextureFormat"] != 1 or len(raw) < W * H:      # 1 = Alpha8
            log(f"Font {d['m_Name']}: kiểu ảnh {td['m_TextureFormat']} chưa hỗ trợ")
            return 0
        raw = bytes(raw[:W * H])
        glyphs = {g["m_Index"]: g for g in d["m_GlyphTable"]}
        cells = [c for c in ch.values() if c["m_GlyphIndex"] in glyphs and glyphs[c["m_GlyphIndex"]].get("m_AtlasIndex", 0) == 0]
        ch = {c["m_Unicode"]: glyphs[c["m_GlyphIndex"]] for c in cells}
        new, rows = compose(d, ch, raw, W, need)
        if not new:
            return 0
        H2 = H + rows["height"]
        td["m_Height"] = H2
        td["image data"] = raw + bytes(rows["pixels"])
        td["m_CompleteImageSize"] = W * H2
        td["m_StreamData"] = {"offset": 0, "size": 0, "path": ""}
        td["m_MipCount"] = 1
        tex.save_typetree(td)
        idx = max(glyphs) + 1
        g0, c0 = d["m_GlyphTable"][0], d["m_CharacterTable"][0]
        for c, m, r in new:
            g = json.loads(json.dumps(g0))
            g["m_Index"] = idx
            g["m_Metrics"] = m
            g["m_GlyphRect"] = {**r, "m_Y": r["m_Y"] + H}
            g["m_Scale"] = 1.0
            if "m_AtlasIndex" in g:
                g["m_AtlasIndex"] = 0
            d["m_GlyphTable"].append(g)
            d["m_CharacterTable"].append({**c0, "m_Unicode": ord(c), "m_GlyphIndex": idx, "m_Scale": 1.0})
            idx += 1
        d["m_CharacterTable"].sort(key=lambda c: c["m_Unicode"])
        d["m_AtlasHeight"] = H2
        o.save_typetree(d)
        mats = d.get("material") or d.get("m_Material")
        mat = o.assets_file.objects.get(mats["m_PathID"]) if mats and mats["m_FileID"] == 0 else None
        if mat:
            md = mat.read_typetree()
            fl = md["m_SavedProperties"]["m_Floats"]
            md["m_SavedProperties"]["m_Floats"] = [(k, float(H2)) if k == "_TextureHeight" else (k, v) for k, v in fl]
            mat.save_typetree(md)
        log(f"Font {d['m_Name']}: vẽ thêm {len(new)} chữ")
        return len(new)

    def _fix_catalog(self, out, log):
        """Addressables từ chối bundle sai CRC. Đặt CRC = 0 (bỏ kiểm tra), giữ nguyên độ dài dữ liệu."""
        p = self.data / "StreamingAssets/aa/catalog.json"
        if not p.exists():
            return
        c = json.loads(p.read_text("utf-8"))
        raw = base64.b64decode(c["m_ExtraDataString"])
        pat = re.compile(b"".join(bytes([b, 0]) for b in b'"m_Crc":') + rb"((?:[0-9]\0)+)")
        zero = lambda m: m[0][:-len(m[1])] + ("0" + " " * (len(m[1]) // 2 - 1)).encode("utf-16le")
        new, n = pat.subn(zero, raw)
        if n:
            c["m_ExtraDataString"] = base64.b64encode(new).decode()
            self.save(out, p.relative_to(self.root), json.dumps(c, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
            log(f"Tắt kiểm tra CRC cho {n} bundle")


def _bytes(v):
    return bytes(v) if isinstance(v, (bytes, bytearray)) else bytes(b & 255 for b in v)


def _name_lang(name):
    m = re.search(r"(?:^|[_\-. ])([a-z]{2}(?:[-_][A-Za-z]{2,4})?|english|vietnamese)$", name, re.I)
    return m[1] if m else name


def compose(d, ch, raw, W, need):
    """Ghép các chữ còn thiếu từ ô ảnh có sẵn. Ảnh atlas có hàng 0 ở dưới cùng."""
    mode, pad = d["m_AtlasRenderMode"], d["m_AtlasPadding"]
    sdf = mode not in RASTER + SMOOTH
    has = lambda c: ord(c) in ch

    def cell(g, m):
        r = g["m_GlyphRect"]
        x0, y0, w, h = r["m_X"] - m, r["m_Y"] - m, r["m_Width"] + 2 * m, r["m_Height"] + 2 * m
        rows = len(raw) // W
        return [[raw[y * W + x] if 0 <= x < W and 0 <= y < rows else 0 for x in range(x0, x0 + w)] for y in range(y0, y0 + h)]

    def box(c):
        m = ch[ord(c)]["m_Metrics"]
        x, y = round(m["m_HorizontalBearingX"]), round(m["m_HorizontalBearingY"])
        r = ch[ord(c)]["m_GlyphRect"]
        return x, y - r["m_Height"], x + r["m_Width"], y

    unit = stem = None
    if sdf or mode in SMOOTH:
        b = box(".") if has(".") else (0, 0, d["m_FaceInfo"]["m_PointSize"] / 10, 0)
        stem = b[2] - b[0]
    else:
        g = 0
        for c in "aeosxAEMRS":
            if has(c):
                img = cell(ch[ord(c)], 0)
                for line in img + [list(z) for z in zip(*img)]:
                    run = 1
                    for a, b in zip(line, line[1:] + [None]):
                        if a == b:
                            run += 1
                        else:
                            g, run = math.gcd(g, run), 1
        unit = max(1, g)
        b = box("l") if has("l") else (0, 0, unit, 0)
        stem = b[2] - b[0] if b[2] - b[0] <= 3 * unit else unit
    m = pad if sdf else 0
    done = []
    for c in need:
        p = marks.plan(c, has, box, unit, stem)
        if not p:
            continue
        g = ch[ord(p.start)]
        img, bb, ex = cell(g, m), box(p.start), p.extent()
        x0, y0 = min(bb[0], math.floor(ex[0])), min(bb[1], math.floor(ex[1]))
        x1, y1 = max(bb[2], math.ceil(ex[2])), max(bb[3], math.ceil(ex[3]))
        w, h = x1 - x0 + 2 * m, y1 - y0 + 2 * m
        px = [[0] * w for _ in range(h)]
        cut = None
        if p.strip_dot:                 # bỏ dấu chấm của i: xoá từ khe hở trở lên
            blank = [y for y in range(len(img)) if max(img[y][m:len(img[y]) - m] or [0]) < 128 and y > len(img) // 3]
            cut = blank[0] if blank else None
        for y, line in enumerate(img):
            if cut is not None and y >= cut:
                continue
            for x, v in enumerate(line):
                px[y + bb[1] - y0][x + bb[0] - x0] = v
        for rx, ry, rw, rh in p.cells:
            for y in range(round(ry - y0), round(ry - y0 + rh)):
                for x in range(round(rx - x0), round(rx - x0 + rw)):
                    px[y][x] = 255
        for pts, r in p.strokes:
            for y in range(h):
                for x in range(w):
                    dist = marks.distance(x - m + x0 + .5, y - m + y0 + .5, pts, r)
                    v = .5 + (dist / (2 * (pad + 1)) if sdf else dist)
                    px[y][x] = max(px[y][x], round(255 * max(0, min(1, v))))
        met = {**g["m_Metrics"], "m_Width": float(x1 - x0), "m_Height": float(y1 - y0),
               "m_HorizontalBearingX": float(x0), "m_HorizontalBearingY": float(y1),
               "m_HorizontalAdvance": g["m_Metrics"]["m_HorizontalAdvance"] + math.ceil(p.grow)}
        done.append((c, met, px, w, h))
    if not done:
        return [], None
    done.sort(key=lambda t: -t[4])
    x, y, line, out = 1, 1, 0, []
    for c, met, px, w, h in done:
        if x + w + 1 > W:
            x, y, line = 1, y + line + 1, 0
        out.append((c, met, px, x, y))
        x, line = x + w + 1, max(line, h)
    height = (y + line + 1 + 3) // 4 * 4
    buf = bytearray(W * height)
    new = []
    for c, met, px, gx, gy in out:
        for k, row in enumerate(px):
            buf[(gy + k) * W + gx:(gy + k) * W + gx + len(row)] = bytes(row)
        new.append((c, met, {"m_X": gx + m, "m_Y": gy + m, "m_Width": len(px[0]) - 2 * m, "m_Height": len(px) - 2 * m}))
    return new, {"height": height, "pixels": buf}


ENGINE = Unity
