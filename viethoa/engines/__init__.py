"""Mỗi engine là một lớp có: detect, langs, extract, fonts, build."""
from ..core import FontInfo, Locked, ToolError, worth  # noqa: F401

VIETNAMESE = {"vi", "vie", "vi-vn", "vi_vn", "vn", "vietnamese"}
ENGLISH = ("en", "eng", "en-us", "en_us", "english", "en-gb", "en_gb")


class Engine:
    id = name = ""

    def __init__(self, root):
        self.root = root

    @classmethod
    def detect(cls, root):
        """Trả về đối tượng engine nếu đúng loại, ngược lại None."""

    def langs(self):
        """{mã ngôn ngữ: số câu}"""
        return {}

    def default_lang(self):
        low = {k.lower(): k for k in self.langs()}
        for e in ENGLISH:
            if e in low:
                return low[e]
        for k in low:
            if k.startswith("en"):
                return low[k]
        return next(iter(self.langs()), "")

    def extract(self, lang):
        return []

    def fonts(self):
        return []

    def build(self, tr, lang, slot, out, fix_fonts, log):
        """Ghi các file đã sửa vào thư mục out, giữ đúng đường dẫn tương đối."""

    def notes(self):
        return []

    def save(self, out, rel, data):
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


def find_engine(root):
    from . import godot, love, renpy, rpgmaker, textfiles, unity, unreal
    for mod in (unity, unreal, love, godot, renpy, rpgmaker, textfiles):
        e = mod.ENGINE.detect(root)
        if e:
            return e
    return None
