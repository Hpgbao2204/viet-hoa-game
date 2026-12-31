import argparse
import sys

from . import __version__, actions, steam
from .core import Locked, ToolError


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    a = argparse.ArgumentParser(prog="viethoa", description="Tool Việt hoá game offline")
    a.add_argument("--version", action="version", version=__version__)
    a.add_argument("--du-an", help="thư mục chứa dự án dịch (mặc định: projects)")
    sub = a.add_subparsers(dest="cmd", required=True)
    sub.add_parser("steam", help="liệt kê game Steam đã cài")
    for name, text in (("quet", "nhận diện engine, ngôn ngữ, font"), ("xuat", "xuất chữ ra file để dịch"),
                       ("kiemtra", "kiểm tra bản dịch"), ("cai", "cài bản dịch vào game"), ("go", "gỡ, trả game về gốc")):
        s = sub.add_parser(name, help=text)
        s.add_argument("game", help="thư mục game")
        if name in ("quet", "xuat", "cai"):
            s.add_argument("--luc-chay", action="store_true", help="Unity: dịch lúc game chạy thay vì sửa file")
        if name == "xuat":
            s.add_argument("--tu", help="mã ngôn ngữ nguồn (mặc định: tiếng Anh)")
        if name == "cai":
            s.add_argument("--vao", help="ghi đè vào ngôn ngữ nào (mặc định: chính ngôn ngữ nguồn)")
            s.add_argument("--giu-font", action="store_true", help="không vá font")
    o = a.parse_args(argv)
    try:
        if o.cmd == "steam":
            for n, p in steam.games().items():
                print(f"{n}\n    {p}")
        elif o.cmd == "quet":
            actions.scan(o.game, home=o.du_an, live=o.luc_chay)
        elif o.cmd == "xuat":
            actions.export(o.game, o.tu, home=o.du_an, live=o.luc_chay)
        elif o.cmd == "kiemtra":
            actions.verify(o.game, home=o.du_an)
        elif o.cmd == "cai":
            actions.install(o.game, o.vao, not o.giu_font, home=o.du_an, live=o.luc_chay)
        else:
            actions.uninstall(o.game, home=o.du_an)
    except Locked as x:
        print(f"GAME BỊ KHOÁ: {x} Tool dừng ở đây.")
        return 2
    except ToolError as x:
        print(f"Lỗi: {x}")
        return 1
    return 0
