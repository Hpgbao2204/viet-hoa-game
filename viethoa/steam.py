"""Tìm game đã cài trong các thư viện Steam."""
import os
import re
from pathlib import Path


def _roots():
    for p in (r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam", os.path.expanduser("~/.steam/steam")):
        if Path(p).is_dir():
            yield Path(p)
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            yield Path(winreg.QueryValueEx(k, "SteamPath")[0])
    except (ImportError, OSError):
        pass


def library():
    """[(tên, thư mục, appid)]"""
    libs, out = set(), {}
    for r in _roots():
        libs.add(r)
        vdf = r / "steamapps/libraryfolders.vdf"
        if vdf.exists():
            for m in re.finditer(r'"path"\s+"(.+?)"', vdf.read_text("utf-8", "ignore")):
                libs.add(Path(m[1].replace("\\\\", "\\")))
    for lib in libs:
        for acf in (lib / "steamapps").glob("appmanifest_*.acf"):
            s = acf.read_text("utf-8", "ignore")
            n, d = re.search(r'"name"\s+"(.+?)"', s), re.search(r'"installdir"\s+"(.+?)"', s)
            if n and d and n[1] != "Steamworks Common Redistributables" and (p := lib / "steamapps/common" / d[1]).is_dir():
                out[n[1]] = (p, acf.stem.split("_")[1])
    return sorted(((n, p, i) for n, (p, i) in out.items()), key=lambda x: x[0].lower())


def games():
    """{tên game: thư mục}"""
    return {n: p for n, p, _ in library()}


ART = {"bia": ("library_600x900.jpg", "library_600x900_2x.jpg", "library_capsule.jpg", "header.jpg"),
       "nen": ("library_hero.jpg", "library_header.jpg", "header.jpg", "library_600x900.jpg"), "logo": ("logo.png",)}


def art(appid, kind):
    """Ảnh bìa, ảnh nền, logo mà Steam đã tải sẵn về máy."""
    for r in _roots():
        c = r / "appcache/librarycache"
        for n in ART[kind]:
            for p in (c / f"{appid}_{n}", c / appid / n, *(c / appid).glob(f"*/{n}")):
                if p.is_file():
                    return p
    return None
