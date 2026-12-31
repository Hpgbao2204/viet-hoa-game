"""Giao diện: chọn game rồi bấm lần lượt từ trái sang phải."""
import os
import queue
import subprocess
import sys
import threading
import traceback
from pathlib import Path

from . import __version__, actions, steam
from .core import Locked, Project, ToolError


def main():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title(f"Việt hoá game {__version__}")
    root.geometry("860x560")
    root.minsize(700, 420)
    q, busy = queue.Queue(), [False]
    games = steam.games()

    top = ttk.Frame(root, padding=10)
    top.pack(fill="x")
    ttk.Label(top, text="Game Steam").grid(row=0, column=0, sticky="w")
    pick = ttk.Combobox(top, values=list(games), state="readonly")
    pick.grid(row=0, column=1, sticky="ew", padx=8, pady=3)
    ttk.Label(top, text="Thư mục game").grid(row=1, column=0, sticky="w")
    path = tk.StringVar()
    ttk.Entry(top, textvariable=path).grid(row=1, column=1, sticky="ew", padx=8, pady=3)
    ttk.Button(top, text="Chọn...", command=lambda: path.set(filedialog.askdirectory() or path.get())).grid(row=1, column=2)
    top.columnconfigure(1, weight=1)
    pick.bind("<<ComboboxSelected>>", lambda e: path.set(str(games[pick.get()])))

    bar = ttk.Frame(root, padding=(10, 0))
    bar.pack(fill="x")
    fix, live = tk.BooleanVar(value=True), tk.BooleanVar(value=False)
    buttons = []

    def show(msg):
        q.put(str(msg))

    def run(title, fn, after=None):
        if busy[0]:
            return
        if not path.get().strip():
            messagebox.showinfo("Việt hoá game", "Chọn game trước đã.")
            return
        busy[0] = True
        for b in buttons:
            b.config(state="disabled")
        show(f"\n--- {title} ---")

        def work():
            try:
                r = fn(path.get().strip())
                if after:
                    after(r)
            except Locked as x:
                show(f"GAME BỊ KHOÁ: {x} Tool dừng ở đây.")
            except ToolError as x:
                show(f"Lỗi: {x}")
            except Exception:
                show(traceback.format_exc())
            q.put(None)

        threading.Thread(target=work, daemon=True).start()

    def reveal(folder):
        if sys.platform == "win32":
            os.startfile(folder)
        else:
            subprocess.Popen(["xdg-open", str(folder)])

    def open_done(p):
        try:
            d = Project(p).done
        except ToolError as x:
            return show(f"Lỗi: {x}")
        d.mkdir(parents=True, exist_ok=True)
        reveal(d)

    for text, cmd in (
        ("1. Quét", lambda: run("Quét", lambda p: actions.scan(p, show, live=live.get()))),
        ("2. Xuất chữ", lambda: run("Xuất chữ", lambda p: actions.export(p, log=show, live=live.get()), lambda r: r and reveal(r.todo))),
        ("3. Bỏ bản dịch vào đây", lambda: open_done(path.get().strip()) if path.get().strip() else None),
        ("4. Kiểm tra", lambda: run("Kiểm tra", lambda p: actions.verify(p, show))),
        ("5. Cài vào game", lambda: run("Cài vào game", lambda p: actions.install(p, None, fix.get(), show, live=live.get()))),
        ("Gỡ", lambda: run("Gỡ", lambda p: actions.uninstall(p, show))),
    ):
        b = ttk.Button(bar, text=text, command=cmd)
        b.pack(side="left", padx=(0, 6))
        buttons.append(b)
    opts = ttk.Frame(root, padding=(10, 6))
    opts.pack(fill="x")
    ttk.Checkbutton(opts, text="Vá font thiếu dấu", variable=fix).pack(side="left")
    ttk.Checkbutton(opts, text="Unity: dịch lúc game chạy (dùng khi sửa file không được)", variable=live).pack(side="left", padx=16)

    box = tk.Text(root, wrap="word", font=("Consolas", 10), state="disabled", padx=8, pady=8)
    box.pack(fill="both", expand=True, padx=10, pady=10)

    def pump():
        while not q.empty():
            m = q.get()
            if m is None:
                busy[0] = False
                for b in buttons:
                    b.config(state="normal")
                continue
            box.config(state="normal")
            box.insert("end", m + "\n")
            box.see("end")
            box.config(state="disabled")
        root.after(100, pump)

    show("Chọn game rồi bấm Quét. Nhớ thoát game trước khi Cài hoặc Gỡ.")
    pump()
    root.mainloop()
    return 0
