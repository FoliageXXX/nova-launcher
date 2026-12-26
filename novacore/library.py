"""聚合层：网页 / 文件夹 / 命令 / 文件 / 场景 —— 用户自己攒出来的启动项。

扫描器只管"装了什么"，这一层管"我还想从这儿打开什么"：
把网址、目录、一段命令拖进来，或者把几个条目打包成一个场景一键起。
这些不受扫描影响，全部落在 library.json 里，重装软件也不会被冲掉。
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import threading
import time
from urllib.parse import urlparse

from . import paths, store, win32

FILE_NAME = "library.json"

KINDS = {
    "url": "网页",
    "folder": "文件夹",
    "script": "命令",
    "file": "文件",
    "scene": "场景",
}
DEFAULT_CAT = "我的"

# 系统自带 MDL2 字体里的符号，用它画出来的图标和资源管理器一个血统
_GLYPH = {
    "url": "\ue774",      # globe
    "folder": "\ue8b7",   # folder
    "script": "\ue756",   # command prompt
    "file": "\ue8a5",     # document
    "scene": "\ue81e",    # stack
    "steam": "\ue7fc",    # game
}
_NEW = 0x08000000  # CREATE_NO_WINDOW：命令跑起来不闪黑框


# --------------------------------------------------------------------- 存储
def path() -> str:
    return os.path.join(paths.data_dir(), FILE_NAME)


def load() -> dict:
    d = store.read_json(path(), {}) or {}
    d.setdefault("items", [])
    d.setdefault("tags", {})
    d.setdefault("alias", {})
    return d


def save(d: dict) -> None:
    store.write_json(path(), d)


def _new_id(seed: str) -> str:
    return hashlib.sha1(("%s|%s" % (seed, time.time())).encode("utf-8")).hexdigest()[:8]


# --------------------------------------------------------------------- 增删改
def _clean_url(u: str) -> str:
    u = (u or "").strip()
    if not u:
        return ""
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.\-]*://", u):
        u = "https://" + u
    return u


def add(kind: str, name: str = "", target: str = "", args: str = "", cwd: str = "",
        cat: str = "", note: str = "", items: list | None = None, appid: str = "") -> dict:
    if kind not in KINDS:
        return {"ok": False, "error": "不支持的类型"}
    d = load()
    target = (target or "").strip().strip('"')
    name = (name or "").strip()
    if kind == "url":
        target = _clean_url(target)
        if not target:
            return {"ok": False, "error": "网址不可为空"}
        host = urlparse(target).netloc or target
        name = name or host
    elif kind == "folder":
        target = os.path.abspath(target)
        if not os.path.isdir(target):
            return {"ok": False, "error": "该文件夹不存在"}
        name = name or os.path.basename(target.rstrip("\\")) or target
    elif kind == "file":
        target = os.path.abspath(target)
        if not os.path.isfile(target):
            return {"ok": False, "error": "该文件不存在"}
        name = name or os.path.splitext(os.path.basename(target))[0]
    elif kind == "script":
        if not target:
            return {"ok": False, "error": "命令不可为空"}
        name = name or target[:14]
    elif kind == "scene":
        items = [x for x in (items or []) if x]
        if not items:
            return {"ok": False, "error": "场景中至少需要一个条目"}
        name = name or "新场景"
    item = {
        "id": _new_id(name + target),
        "kind": kind,
        "name": name,
        "target": target,
        "args": (args or "").strip(),
        "cwd": (cwd or "").strip(),
        "cat": (cat or DEFAULT_CAT),
        "note": note or "",
        "items": items or [],
        "appid": appid or "",
        "added": time.time(),
    }
    d["items"].append(item)
    save(d)
    return {"ok": True, "item": item}


def update(item_id: str, patch: dict) -> dict:
    d = load()
    for it in d["items"]:
        if it["id"] == item_id:
            for k in ("name", "target", "args", "cwd", "cat", "note", "items"):
                if k in patch:
                    it[k] = patch[k]
            save(d)
            return {"ok": True, "item": it}
    return {"ok": False, "error": "该条目不存在"}


def remove(item_id: str) -> dict:
    d = load()
    n = len(d["items"])
    d["items"] = [it for it in d["items"] if it["id"] != item_id]
    d["tags"].pop("lib-" + item_id, None)
    d["alias"].pop("lib-" + item_id, None)
    save(d)
    return {"ok": len(d["items"]) < n}


def set_tags(entry_id: str, tags: list) -> dict:
    d = load()
    tags = [str(t).strip() for t in (tags or []) if str(t).strip()][:8]
    if tags:
        d["tags"][entry_id] = tags
    else:
        d["tags"].pop(entry_id, None)
    save(d)
    return {"ok": True, "tags": tags}


def set_alias(entry_id: str, alias: str) -> dict:
    d = load()
    alias = (alias or "").strip()
    if alias:
        d["alias"][entry_id] = alias
    else:
        d["alias"].pop(entry_id, None)
    save(d)
    return {"ok": True, "alias": alias}


def all_tags() -> dict:
    d = load()
    out: dict[str, int] = {}
    for tags in d["tags"].values():
        for t in tags:
            out[t] = out.get(t, 0) + 1
    return out


# --------------------------------------------------------------------- 启动
def _renderer() -> str:
    """自带的那套 Chromium：网页应用要开成独立窗口，不能寄生在主界面里。"""
    cands = [
        os.path.join(paths.app_dir(), "renderer", "chrome.exe"),
        os.path.join(paths.ROOT, "renderer", "chrome.exe"),
    ]
    for c in cands:
        if os.path.isfile(c):
            return c
    return ""


def _run_hidden(cmd: list, cwd: str = "") -> int:
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    p = subprocess.Popen(cmd, cwd=cwd or None, creationflags=_NEW,
                         startupinfo=si, close_fds=True)
    return p.pid


def _launch_url(item: dict) -> dict:
    url = item.get("target") or ""
    exe = _renderer()
    if not exe:
        win32.shell_execute(url)
        return {"ok": True, "mode": "browser"}
    prof = os.path.join(paths.data_dir(), "webapps", item["id"])
    os.makedirs(prof, exist_ok=True)
    _run_hidden([
        exe, "--app=" + url, "--user-data-dir=" + prof,
        "--window-size=1280,860", "--no-first-run", "--no-default-browser-check",
        "--disable-features=Translate,MediaRouter",
    ])
    return {"ok": True, "mode": "app-window"}


def _launch_script(item: dict) -> dict:
    target = item.get("target") or ""
    cwd = item.get("cwd") or os.path.dirname(target) or os.path.expanduser("~")
    if not os.path.isdir(cwd):
        cwd = os.path.expanduser("~")
    low = target.lower()
    if low.endswith(".ps1"):
        ps = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32",
                          "WindowsPowerShell", "v1.0", "powershell.exe")
        cmd = [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", target]
    elif low.endswith(".py"):
        cmd = ["python", target]
    else:
        cmd = ["cmd.exe", "/c", target]
    if item.get("args"):
        cmd += item["args"].split()
    _run_hidden(cmd, cwd)
    return {"ok": True, "mode": "script"}


def _launch_item(item: dict) -> dict:
    kind = item.get("kind")
    if kind == "url":
        return _launch_url(item)
    if kind == "folder":
        win32.shell_execute(item["target"])
        return {"ok": True, "mode": "folder"}
    if kind == "file":
        win32.shell_execute(item["target"])
        return {"ok": True, "mode": "file"}
    if kind == "script":
        return _launch_script(item)
    return {"ok": False, "error": "这个条目没有可启动的入口"}


def _launch_scene(item: dict) -> dict:
    from . import aggregate  # 延后导入：aggregate 反过来要用本模块

    refs = list(item.get("items") or [])

    def run():
        for i, ref in enumerate(refs):
            try:
                aggregate.launch_ref(ref)
            except Exception:  # noqa: BLE001
                pass
            if i + 1 < len(refs):
                time.sleep(0.45)

    threading.Thread(target=run, daemon=True).start()
    return {"ok": True, "mode": "scene", "count": len(refs)}


def launch(item_id: str) -> dict:
    d = load()
    for it in d["items"]:
        if it["id"] == item_id:
            if it.get("kind") == "scene":
                return _launch_scene(it)
            return _launch_item(it)
    return {"ok": False, "error": "条目不存在，可能已被删除"}


# --------------------------------------------------------------------- 图标
def _glyph_tile(kind: str, size: int = 256):
    """网页/命令/场景这些没有 exe，用系统符号画一张同风格的方块图标。"""
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = int(size * 0.22)
    d.rounded_rectangle([2, 2, size - 3, size - 3], radius=r,
                        fill=(244, 243, 240, 255), outline=(222, 220, 214, 255), width=2)
    font = None
    for name in ("segmdl2.ttf", "SegoeIcons.ttf"):
        f = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts", name)
        if os.path.isfile(f):
            try:
                font = ImageFont.truetype(f, int(size * 0.52))
                break
            except OSError:
                font = None
    g = _GLYPH.get(kind, "\ue8a5")
    if font is None:
        font = ImageFont.load_default()
    box = d.textbbox((0, 0), g, font=font)
    d.text(((size - (box[2] - box[0])) / 2 - box[0], (size - (box[3] - box[1])) / 2 - box[1]),
           g, font=font, fill=(42, 46, 53, 255))
    return img


def icon_file(item: dict, size: int = 256) -> str:
    key = "lib_" + hashlib.sha1(("%s|%s|%s" % (item["id"], item.get("kind"), size))
                                .encode("utf-8")).hexdigest()[:16]
    f = os.path.join(paths.icon_dir(), key + ".png")
    if os.path.isfile(f):
        return f
    kind = item.get("kind") or "file"
    img = None
    if kind == "folder":
        try:
            img = win32.folder_icon(size)
        except Exception:  # noqa: BLE001
            img = None
    elif kind in ("file", "script"):
        try:
            t = item.get("target") or ""
            img = win32.extract_icon(t, t, "", size, "") if os.path.isfile(t) else None
        except Exception:  # noqa: BLE001
            img = None
    if img is None:
        img = _glyph_tile(kind, size)
    try:
        img.convert("RGBA").save(f, "PNG")
    except OSError:
        return f
    return f
