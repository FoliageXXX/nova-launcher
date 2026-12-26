"""把「扫描出来的软件」「自己攒的聚合条目」「Steam 库里的游戏」并成同一批能启动的东西。

前端不需要知道谁是谁：都长得像 app（有 id / 名字 / 图标 / 分类 / 徽标），
点下去统一走 engine.launch，里面按 id 前缀分派。
"""

from __future__ import annotations

import hashlib
import os

from . import library, localsearch, paths, pinyin, steamlib, win32

LIB_PREFIX = "lib-"
STM_PREFIX = "stm-"

PAGES = [
    {"id": "page:apps", "label": "软件", "mode": "apps", "hint": "页面"},
    {"id": "page:docs", "label": "文档", "mode": "docs", "hint": "页面"},
    {"id": "page:images", "label": "图片", "mode": "images", "hint": "页面"},
    {"id": "page:videos", "label": "视频", "mode": "videos", "hint": "页面"},
    {"id": "page:audio", "label": "音频", "mode": "audio", "hint": "页面"},
    {"id": "page:folders", "label": "文件", "mode": "folders", "hint": "页面"},
    {"id": "page:space", "label": "存储", "mode": "space", "hint": "页面"},
    {"id": "page:settings", "label": "设置", "mode": "settings", "hint": "页面"},
]


# ------------------------------------------------------------------ 条目转换
def _base(entry_id: str, name: str, kind: str, cat: str, target: str,
          badge: str, tags: list, pins: set, hidden: set, launches: dict,
          version: str = "", publisher: str = "", desc: str = "") -> dict:
    rec = launches.get(entry_id) or {}
    return {
        "id": entry_id,
        "name": name,
        "exe": "",
        "lnk": "",
        "kind": kind,
        "section": "apps",
        "category": cat or "我的",
        "version": version,
        "publisher": publisher,
        "installDir": target,
        "sources": ["library"],
        "exists": True,
        "lowValue": False,
        "variants": [],
        "desc": desc,
        "badge": badge,
        "tags": tags,
        "mine": True,
        "pinned": entry_id in pins,
        "hidden": entry_id in hidden,
        "count": int(rec.get("count") or 0),
        "last": int(rec.get("last") or 0),
        "icon": "/api/icon?id=" + entry_id,
    }


def library_entries(pins: set, hidden: set, launches: dict) -> list:
    d = library.load()
    tags_map = d.get("tags") or {}
    alias = d.get("alias") or {}
    out = []
    for it in d.get("items") or []:
        eid = LIB_PREFIX + it["id"]
        kind = it.get("kind") or "file"
        target = it.get("target") or ""
        if kind == "scene":
            disp = "%d 个条目" % len(it.get("items") or [])
        elif kind == "url":
            disp = target.replace("https://", "").replace("http://", "").rstrip("/")
        else:
            disp = target
        out.append(_base(
            eid, alias.get(eid) or it.get("name") or "未命名", kind,
            it.get("cat") or library.DEFAULT_CAT, disp,
            library.KINDS.get(kind, "条目"), tags_map.get(eid) or [],
            pins, hidden, launches, publisher="我的合集",
            desc=it.get("note") or "",
        ))
    return out


def steam_entries(apps: list, pins: set, hidden: set, launches: dict) -> list:
    """Steam 库里已经装了的游戏；扫描器已经认出来的就不重复摆。"""
    try:
        games = steamlib.cached()
    except Exception:  # noqa: BLE001
        return []
    known = []
    known_names = set()
    for a in apps:
        known.append((
            (a.get("install_dir") or "").lower().rstrip("\\"),
            (a.get("exe") or "").lower(),
        ))
        known_names.add((a.get("name") or "").lower())
    out = []
    for g in games:
        gd = (g.get("dir") or "").lower().rstrip("\\")
        if g["name"].lower() in known_names:
            continue
        if gd and any(d == gd or (e and e.startswith(gd + "\\")) for d, e in known):
            continue
        eid = STM_PREFIX + g["appid"]
        out.append(_base(
            eid, g["name"], "steam", "游戏", g.get("dir") or "",
            "Steam", [], pins, hidden, launches,
            publisher="Steam", desc="Steam 库",
        ))
    return out


# ------------------------------------------------------------------ 启动分派
def launch_ref(ref: str) -> dict:
    if ref.startswith(LIB_PREFIX):
        return library.launch(ref[len(LIB_PREFIX):])
    if ref.startswith(STM_PREFIX):
        win32.shell_execute("steam://rungameid/" + ref[len(STM_PREFIX):])
        return {"ok": True, "mode": "steam"}
    return {"ok": False, "error": "未知条目"}


def name_of(entry_id: str) -> str:
    if entry_id.startswith(LIB_PREFIX):
        d = library.load()
        alias = d.get("alias") or {}
        for it in d.get("items") or []:
            if it["id"] == entry_id[len(LIB_PREFIX):]:
                return alias.get(entry_id) or it.get("name") or ""
    if entry_id.startswith(STM_PREFIX):
        appid = entry_id[len(STM_PREFIX):]
        try:
            for g in steamlib.cached():
                if g["appid"] == appid:
                    return g["name"]
        except Exception:  # noqa: BLE001
            return ""
    return ""


def launch(ref: str, eng=None) -> dict:
    if ref.startswith(LIB_PREFIX):
        return library.launch(ref[len(LIB_PREFIX):])
    if ref.startswith(STM_PREFIX):
        res = win32.shell_execute("steam://rungameid/" + ref[len(STM_PREFIX):])
        return {"ok": True, "mode": "steam"} if res > 32 else {"ok": False, "error": "Steam 没有响应"}
    if eng is not None:
        return eng.launch(ref)
    return {"ok": False, "error": "未知条目"}


def icon_file(entry_id: str, size: int = 256) -> str:
    if entry_id.startswith(LIB_PREFIX):
        d = library.load()
        for it in d.get("items") or []:
            if it["id"] == entry_id[len(LIB_PREFIX):]:
                return library.icon_file(it, size)
        return library.icon_file({"id": entry_id, "kind": "file", "target": ""}, size)
    if entry_id.startswith(STM_PREFIX):
        appid = entry_id[len(STM_PREFIX):]
        out = os.path.join(paths.icon_dir(), "stm_%s.png" % appid)
        if os.path.isfile(out):
            return out
        src = ""
        try:
            for g in steamlib.cached():
                if g["appid"] == appid:
                    src = g.get("icon") or ""
                    break
        except Exception:  # noqa: BLE001
            src = ""
        if src and os.path.isfile(src):
            try:
                from PIL import Image

                im = Image.open(src).convert("RGBA")
                im.thumbnail((size, size))
                canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
                canvas.paste(im, ((size - im.width) // 2, (size - im.height) // 2))
                canvas.save(out, "PNG")
                return out
            except Exception:  # noqa: BLE001
                pass
        return library.icon_file({"id": appid, "kind": "steam", "target": ""}, size)
    return ""


# ------------------------------------------------------------------ 搜索
def _score(name: str, q: str, extra: list) -> int:
    low = (name or "").lower()
    if not low:
        return 0
    if low == q:
        return 1000
    if low.startswith(q):
        return 820
    if q in low:
        return 620
    ini = pinyin.initials(name)
    if ini and ini.startswith(q):
        return 540
    if q in ini:
        return 460
    py = pinyin.full(name)
    if py and (py.startswith(q) or q in py):
        return 430
    for text, weight in extra:
        t = (text or "").lower()
        if t and q in t:
            return weight
    return 0


def search(q: str, apps: list, extra_entries: list, limit: int = 16) -> dict:
    q = (q or "").strip()
    if not q:
        return {"apps": [], "files": [], "pages": [], "q": ""}
    low = q.lower()
    hit_apps = []
    for a in list(extra_entries) + list(apps):
        extra = [(a.get("publisher"), 300), ((a.get("installDir") or a.get("exe") or ""), 140)]
        extra += [(t, 470) for t in (a.get("tags") or [])]
        extra.append((a.get("desc"), 220))
        s = _score(a.get("name") or "", low, extra)
        if s:
            hit_apps.append((s + min(40, int(a.get("count") or 0)), a))
    hit_apps.sort(key=lambda x: -x[0])
    files = localsearch.query(low, limit=8)
    pages = []
    for p in PAGES:
        s = _score(p["label"], low, [])
        if s or low in p["mode"]:
            pages.append(p)
    return {
        "q": q,
        "apps": [a for _, a in hit_apps[:limit]],
        "files": files,
        "pages": pages[:4],
    }


def summary(pins: set) -> dict:
    d = library.load()
    items = d.get("items") or []
    steam_n = 0
    try:
        steam_n = len(steamlib.cached())
    except Exception:  # noqa: BLE001
        steam_n = 0
    return {
        "count": len(items),
        "kinds": {k: sum(1 for i in items if i.get("kind") == k) for k in library.KINDS},
        "tags": library.all_tags(),
        "steam": steam_n,
        "files": localsearch.info(),
    }
