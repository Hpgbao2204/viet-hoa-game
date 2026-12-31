"""Các thao tác dùng chung cho dòng lệnh và giao diện."""
from .core import Locked, Project, ToolError
from .engines import VIETNAMESE, find_engine


def engine_of(p):
    e = find_engine(p.game)
    if not e:
        raise ToolError("Chưa nhận ra engine của game này.")
    return e


def scan(path, log=print, home=None):
    p = Project(path, home)
    e = engine_of(p)
    log(f"Game  : {p.game.name}")
    log(f"Engine: {e.name}")
    langs = e.langs()
    if not langs:
        log("Không tìm thấy bảng chữ nào tool đọc được.")
    else:
        log("Ngôn ngữ: " + ", ".join(f"{k} ({n})" for k, n in sorted(langs.items())))
        log(f"Sẽ dịch từ: {e.default_lang()}")
    vi = [k for k in langs if k.lower() in VIETNAMESE]
    if vi:
        log(f">>> Game CÓ SẴN tiếng Việt ({vi[0]}). Thử chọn trong phần cài đặt game trước đã.")
    fs = e.fonts()
    if fs:
        log("Font:")
        for f in fs:
            state = "đủ tiếng Việt" if f.missing == 0 else "không đọc được" if f.missing < 0 else \
                f"thiếu {f.missing} chữ" + (", tool vá được" if f.can_fix else ", tool chưa vá được loại này")
            log(f"  {f.name} [{f.kind}]: {state}")
    for n in e.notes():
        log("Lưu ý: " + n)
    if p.state.exists():
        log("Bản Việt hoá đang được cài.")
    return e


def export(path, lang=None, log=print, home=None):
    p = Project(path, home)
    if p.state.exists():
        raise ToolError("Game đang cài bản Việt hoá. Gỡ ra rồi hãy xuất chữ gốc.")
    e = engine_of(p)
    lang = lang or e.default_lang()
    if lang not in e.langs():
        raise ToolError(f"Game không có ngôn ngữ '{lang}'.")
    p.export(e, lang, log)
    return p


def verify(path, log=print, home=None):
    p = Project(path, home)
    p.read_done(log)
    return p


def install(path, slot=None, fix_fonts=True, log=print, home=None):
    p = Project(path, home)
    p.uninstall(log, quiet=True)
    p.install(engine_of(p), slot, fix_fonts, log)
    return p


def uninstall(path, log=print, home=None):
    Project(path, home).uninstall(log)


__all__ = ["scan", "export", "verify", "install", "uninstall", "Locked", "ToolError"]
