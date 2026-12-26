"""本地文件索引：让搜索框能直接搜到文件和文件夹。

全盘遍历太慢，所以只吃"用户真的会去翻的地方"：桌面、下载、文档、图片、视频、
音乐，加上每个固定盘根目录下三层（跳过 Windows / Program Files / AppData 这些）。
索引落在 fileindex.json，超过一小时在后台重建，查询永远走内存。
"""

from __future__ import annotations

import os
import threading
import time

from . import paths, store

FILE = "fileindex.json"
MAX_ITEMS = 60000
MAX_AGE = 3600
_SKIP = {
    "windows", "windows.old", "$recycle.bin", "system volume information", "program files",
    "program files (x86)", "programdata", "appdata", "recovery", "$windows.~bt",
    "node_modules", ".git", "__pycache__", "venv", ".venv", "site-packages",
}

_lock = threading.Lock()
_state: dict = {"items": [], "built": 0.0, "building": False, "root": ""}


def _cache() -> str:
    return os.path.join(paths.data_dir(), FILE)


def _user_dirs() -> list:
    home = os.path.expanduser("~")
    out = []
    for name in ("Desktop", "Downloads", "Documents", "Pictures", "Videos", "Music"):
        p = os.path.join(home, name)
        if os.path.isdir(p):
            out.append(p)
    one = os.path.join(home, "OneDrive")
    for name in ("Desktop", "Documents", "Pictures"):
        p = os.path.join(one, name)
        if os.path.isdir(p):
            out.append(p)
    return out


def _drives() -> list:
    out = []
    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        root = letter + ":\\"
        try:
            if os.path.isdir(root):
                out.append(root)
        except OSError:
            continue
    return out


def _walk(root: str, depth: int, budget: list) -> None:
    base_depth = root.rstrip("\\").count("\\")
    for cur, dirs, files in os.walk(root):
        if budget[0] <= 0:
            return
        dirs[:] = [d for d in dirs if d.lower() not in _SKIP and not d.startswith("$")]
        if depth and cur.count("\\") - base_depth >= depth:
            dirs[:] = []
        for name in files:
            if budget[0] <= 0:
                return
            p = os.path.join(cur, name)
            _state["items"].append([name.lower(), p, 0])
            budget[0] -= 1
        for d in dirs:
            if budget[0] <= 0:
                return
            p = os.path.join(cur, d)
            _state["items"].append([d.lower(), p, 1])
            budget[0] -= 1


def build() -> None:
    with _lock:
        if _state["building"]:
            return
        _state["building"] = True
        _state["items"] = []
    try:
        budget = [MAX_ITEMS]
        for d in _user_dirs():
            _walk(d, 0, budget)  # 用户目录不设深度，全给
            if budget[0] <= 0:
                break
        if budget[0] > 0:
            half = max(4000, budget[0] // max(1, len(_drives() or [1])))
            for d in _drives():
                _walk(d, 3, [half])
                budget[0] -= half
        _state["built"] = time.time()
        store.write_json(_cache(), {"built": _state["built"], "items": _state["items"]})
    except Exception:  # noqa: BLE001
        pass
    finally:
        _state["building"] = False


def ensure() -> None:
    """第一次用到就加载缓存；缓存过期就在后台重建，不挡查询。"""
    if _state["items"] or _state["building"]:
        pass
    if not _state["items"]:
        d = store.read_json(_cache(), {}) or {}
        items = d.get("items") or []
        if items:
            _state["items"] = items
            _state["built"] = float(d.get("built") or 0)
    if time.time() - float(_state["built"] or 0) > MAX_AGE:
        threading.Thread(target=build, daemon=True).start()


def query(q: str, limit: int = 8) -> list:
    q = (q or "").strip().lower()
    if len(q) < 2:
        return []
    ensure()
    hits = []
    for low, p, isdir in _state["items"]:
        if q in low:
            score = 100 if low.startswith(q) else 60
            score += 20 if isdir else 0
            hits.append((score + min(30, len(low) // 8), p, isdir))
        if len(hits) > 400:
            break
    hits.sort(key=lambda x: -x[0])
    out = []
    for _, p, isdir in hits[:limit]:
        out.append({
            "path": p,
            "name": os.path.basename(p.rstrip("\\")) or p,
            "dir": os.path.dirname(p),
            "isDir": bool(isdir),
        })
    return out


def info() -> dict:
    ensure()
    return {"count": len(_state["items"]), "built": int(_state["built"] or 0),
            "building": bool(_state["building"])}
