"""Các thao tác dùng chung cho dòng lệnh và giao diện."""
from .core import Locked, Project, ToolError
from .engines import VIETNAMESE, find_engine
from .live import Live, active


def engine_of(p, live=False, log=print):
    """Chọn cách làm: sửa file nếu được, không thì dịch lúc game chạy (Unity)."""
    e = find_engine(p.game)
    if not e:
        raise ToolError("Chưa nhận ra engine của game này.")
    if e.id != "unity":
        if live:
            raise ToolError("Dịch lúc game chạy chỉ có cho Unity.")
        return e
    if live or active(p.live):
        return Live(e, p.live)
    try:
        if e.langs():
            return e
        log("Không thấy bảng chữ trong file game.")
    except Locked as x:
        log(f"{x}")
    log("=> Dùng cách dịch lúc game chạy.")
    return Live(e, p.live)


def scan(path, log=print, home=None, live=False):
    p = Project(path, home)
    e = engine_of(p, live, log)
    log(f"Game  : {p.game.name}")
    log(f"Engine: {e.name}")
    if e.id == "unity-live":
        if e.attached:
            log(f"Đã gom được {sum(e.langs().values())} câu. Chơi thêm rồi bấm Xuất chữ để lấy câu mới.")
        else:
            log("Bấm Xuất chữ để gắn công cụ gom chữ vào game (tải khoảng 1,5 đến 35 MB).")
        return e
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
    if p.installed():
        log("Bản Việt hoá đang được cài.")
    return e


def export(path, lang=None, log=print, home=None, live=False):
    p = Project(path, home)
    if p.installed():
        raise ToolError("Game đang cài bản Việt hoá. Gỡ ra rồi hãy xuất chữ gốc.")
    e = engine_of(p, live, log)
    if e.id == "unity-live":
        if not e.attached:
            e.attach(log)
        if not e.extract(""):
            log("Giờ mở game lên chơi một lúc (lần đầu mở chậm), đi qua càng nhiều màn hình càng tốt,")
            log("rồi quay lại bấm Xuất chữ lần nữa.")
            p.dir.mkdir(parents=True, exist_ok=True)
            return None
        p.export(e, "man-hinh", log)
        return p
    lang = lang or e.default_lang()
    if lang not in e.langs():
        raise ToolError(f"Game không có ngôn ngữ '{lang}'.")
    p.export(e, lang, log)
    return p


def verify(path, log=print, home=None):
    p = Project(path, home)
    p.read_done(log)
    return p


def install(path, slot=None, fix_fonts=True, log=print, home=None, live=False):
    p = Project(path, home)
    p.uninstall(log, quiet=True)
    e = engine_of(p, live, log)
    try:
        if e.id == "unity-live":
            _, tr, _ = p.read_done(log)
            if not tr:
                raise ToolError(f"Chưa có bản dịch nào trong {p.done}")
            e.apply(tr, log)
        else:
            p.install(e, slot, fix_fonts, log)
    except PermissionError as x:
        raise ToolError(f"Không ghi được {x.filename}. Thoát game rồi thử lại.")
    return p


def uninstall(path, log=print, home=None):
    p = Project(path, home)
    try:
        if active(p.live):
            Live(find_engine(p.game), p.live).detach(log)
        if p.installed() or not p.live.exists():
            p.uninstall(log)
    except PermissionError as x:
        raise ToolError(f"Không xoá được {x.filename}. Thoát game rồi thử lại.")


__all__ = ["scan", "export", "verify", "install", "uninstall", "Locked", "ToolError"]
