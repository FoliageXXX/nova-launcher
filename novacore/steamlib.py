"""Steam 库：把「库里但没在开始菜单里」的游戏也摆上台面。

扫描器只认开始菜单和注册表，Steam 里有些游戏压根不写快捷方式；
这里直接读 steamapps 的 appmanifest，顺手把 Steam 自己缓存的正版封面捞出来当图标。
"""

from __future__ import annotations

import glob
import os
import re
import time

from . import paths, store

FILE = "steam.json"
MAX_AGE = 6 * 3600


def _reg_steam() -> list:
    out = []
    try:
        import winreg

        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for key in (r"Software\Valve\Steam", r"SOFTWARE\WOW6432Node\Valve\Steam"):
                try:
                    with winreg.OpenKey(root, key) as k:
                        for name in ("SteamPath", "InstallPath"):
                            try:
                                v, _ = winreg.QueryValueEx(k, name)
                                if v and os.path.isdir(v):
                                    out.append(os.path.normpath(v))
                            except OSError:
                                pass
                except OSError:
                    pass
    except Exception:  # noqa: BLE001
        pass
    for c in (r"C:\Program Files (x86)\Steam", r"D:\Steam", r"E:\Steam",
              r"D:\steam", r"E:\SteamLibrary"):
        if os.path.isdir(c):
            out.append(c)
    seen, uniq = set(), []
    for p in out:
        k = os.path.normcase(p)
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    return uniq


def _libraries(roots: list) -> list:
    libs = []
    for r in roots:
        libs.append(r)
        vdf = os.path.join(r, "steamapps", "libraryfolders.vdf")
        if os.path.isfile(vdf):
            try:
                txt = open(vdf, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            for m in re.finditer(r'"path"\s*"([^"]+)"', txt):
                p = m.group(1).replace("\\\\", "\\")
                if os.path.isdir(p):
                    libs.append(p)
    seen, uniq = set(), []
    for p in libs:
        k = os.path.normcase(p)
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    return uniq


def _kv(txt: str) -> dict:
    d = {}
    for m in re.finditer(r'"([^"]+)"\s*"([^"]*)"', txt):
        d[m.group(1).lower()] = m.group(2)
    return d


def _icon_path(lib: str, appid: str) -> str:
    cache = os.path.join(lib, "appcache", "librarycache")
    for name in ("%s_icon.jpg" % appid, "%s_icon.png" % appid, "%s_logo.png" % appid):
        p = os.path.join(cache, name)
        if os.path.isfile(p):
            return p
    for m in glob.glob(os.path.join(cache, "%s_*.jpg" % appid)):
        return m
    return ""


def scan() -> list:
    games = []
    for lib in _libraries(_reg_steam()):
        for acf in glob.glob(os.path.join(lib, "steamapps", "appmanifest_*.acf")):
            try:
                txt = open(acf, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            kv = _kv(txt)
            appid = kv.get("appid") or ""
            name = kv.get("name") or ""
            if not appid or not name:
                continue
            if kv.get("lastupdated") and not kv.get("installdir"):
                continue
            games.append({
                "appid": appid,
                "name": name,
                "dir": os.path.join(lib, "steamapps", "common", kv.get("installdir") or ""),
                "size": int(kv.get("sizeofdisk") or 0),
                "last": int(kv.get("lastplayed") or 0),
                "icon": _icon_path(lib, appid),
                "lib": lib,
            })
    games.sort(key=lambda g: (-g["last"], g["name"].lower()))
    return games


def cached(force: bool = False) -> list:
    p = os.path.join(paths.data_dir(), FILE)
    d = store.read_json(p, {}) or {}
    if not force and d.get("games") and time.time() - float(d.get("at") or 0) < MAX_AGE:
        return d["games"]
    games = scan()
    store.write_json(p, {"at": time.time(), "games": games})
    return games
