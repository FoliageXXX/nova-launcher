"""文档索引：把本机的 Word / PPT / Excel / PDF / 文本 收进 Nova 统一管理。

设计取向（用户对性能极敏感）：
  * 纯标准库 os.scandir 遍历，不用 COM、不读文件内容，只读目录项属性；
  * 只扫用户自己的几个常用目录，深度与总量都有上限，遇到系统/缓存目录直接跳过；
  * 扫描在后台线程里跑，界面永远不阻塞；
  * 结果落 docs.json，启动时直接读缓存，只有在用户打开「文档」或手动重扫时才真扫。
"""
from __future__ import annotations

import hashlib
import os
import threading
import time

from . import paths, store

# 扩展名 → 归类。WPS 的 et/dps/wps 与 Office 放在一起，用户不必区分。
KIND_OF_EXT = {
    "doc": "word", "docx": "word", "docm": "word", "dot": "word", "dotx": "word",
    "wps": "word", "rtf": "word", "odt": "word",
    "ppt": "ppt", "pptx": "ppt", "pptm": "ppt", "pps": "ppt", "ppsx": "ppt",
    "pot": "ppt", "potx": "ppt", "dps": "ppt", "odp": "ppt",
    "xls": "excel", "xlsx": "excel", "xlsm": "excel", "xlsb": "excel", "csv": "excel",
    "et": "excel", "ett": "excel", "ods": "excel",
    "pdf": "pdf",
    "txt": "text", "md": "text",
}

KIND_LABEL = {"word": "Word", "ppt": "PPT", "excel": "表格", "pdf": "PDF", "text": "文本"}

# 这些目录名一律不进去：缓存、依赖、系统
SKIP_DIRS = {
    "appdata", "node_modules", ".git", ".svn", ".hg", "__pycache__", ".idea", ".vscode",
    "$recycle.bin", "system volume information", "windows", "program files",
    "program files (x86)", "programdata", "temp", "tmp", "cache", "caches",
    "bin", "obj", "debug", "release", "packages", ".nuget", ".gradle", ".m2",
    "windowspowershell", "powershell", "wsl",  # 系统脚本日志不是用户文档
}

MAX_FILES = 6000          # 总上限，超过就停（保证最坏情况也可控）
MAX_DEPTH = 6             # 目录深度上限
MAX_SECONDS = 20.0        # 时间上限，到点就收工，先给用户已经扫到的


def _known_roots() -> list[tuple[str, str]]:
    """(显示名, 绝对路径)：用户自己的常用目录。"""
    home = os.path.expanduser("~")
    out: list[tuple[str, str]] = []
    for label, rel in (
        ("桌面", "Desktop"),
        ("文档", "Documents"),
        ("下载", "Downloads"),
        ("OneDrive", os.path.join("OneDrive", "Documents")),
        ("OneDrive 桌面", os.path.join("OneDrive", "Desktop")),
    ):
        p = os.path.join(home, rel)
        if os.path.isdir(p):
            out.append((label, p))
    # 用户可能把资料放在别的盘：读一下常见盘符的「文档」目录
    for drive in ("D:", "E:", "F:"):
        for rel in ("文档", "Documents"):
            p = os.path.join(drive + os.sep, rel)
            if os.path.isdir(p):
                out.append((drive + " " + rel, p))
    # 去重（OneDrive 与本地目录可能是同一个）
    seen, uniq = set(), []
    for label, p in out:
        key = os.path.normcase(os.path.abspath(p))
        if key in seen:
            continue
        seen.add(key)
        uniq.append((label, p))
    return uniq


def _doc_id(path: str) -> str:
    return hashlib.sha1(os.path.normcase(path).encode("utf-8", "ignore")).hexdigest()[:14]


def _iter_dir(root: str, deadline: float):
    stack = [(root, 0)]
    while stack:
        if time.time() > deadline:
            return
        cur, depth = stack.pop()
        try:
            it = os.scandir(cur)
        except OSError:
            continue
        with it:
            for entry in it:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if depth + 1 > MAX_DEPTH:
                            continue
                        name = entry.name
                        if name.startswith(".") or name.lower() in SKIP_DIRS:
                            continue
                        stack.append((entry.path, depth + 1))
                    elif entry.is_file(follow_symlinks=False):
                        yield entry
                except OSError:
                    continue


def scan(limit: int = MAX_FILES) -> dict:
    started = time.time()
    deadline = started + MAX_SECONDS
    seen: dict[str, dict] = {}
    for label, root in _known_roots():
        for entry in _iter_dir(root, deadline):
            if len(seen) >= limit or time.time() > deadline:
                break
            name = entry.name
            dot = name.rfind(".")
            if dot <= 0:
                continue
            ext = name[dot + 1:].lower()
            kind = KIND_OF_EXT.get(ext)
            if not kind:
                continue
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            item = {
                "id": _doc_id(entry.path),
                "name": name[:dot] if dot > 0 else name,
                "ext": ext,
                "kind": kind,
                "path": entry.path,
                "dir": os.path.dirname(entry.path),
                "size": int(st.st_size),
                "mtime": int(st.st_mtime),
                "root": label,
            }
            seen[item["id"]] = item
    docs = sorted(seen.values(), key=lambda d: d["mtime"], reverse=True)
    counts: dict[str, int] = {}
    for d in docs:
        counts[d["kind"]] = counts.get(d["kind"], 0) + 1
    return {
        "docs": docs,
        "scanned_at": int(time.time()),
        "seconds": round(time.time() - started, 2),
        "roots": [{"label": lb, "path": p} for lb, p in _known_roots()],
        "counts": counts,
    }


class DocIndex:
    """文档索引的持有者：缓存 + 后台扫描 + 打开/定位。"""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.docs: list[dict] = []
        self.by_id: dict[str, dict] = {}
        self.scanned_at = 0
        self.seconds = 0.0
        self.counts: dict[str, int] = {}
        self.roots: list[dict] = []
        self.scanning = False
        self.error = ""
        self._load()

    # -- cache -------------------------------------------------------------
    def _path(self) -> str:
        return os.path.join(paths.data_dir(), "docs.json")

    def _load(self) -> None:
        data = store.read_json(self._path(), {}) or {}
        docs = data.get("docs") or []
        if docs:
            self.docs = docs
            self.by_id = {d["id"]: d for d in docs}
            self.scanned_at = int(data.get("scanned_at") or 0)
            self.seconds = float(data.get("seconds") or 0)
            self.counts = data.get("counts") or {}
            self.roots = data.get("roots") or []

    def _save(self) -> None:
        with self.lock:
            store.write_json(self._path(), {
                "docs": self.docs,
                "scanned_at": self.scanned_at,
                "seconds": self.seconds,
                "counts": self.counts,
                "roots": self.roots,
            })

    # -- scan --------------------------------------------------------------
    def rescan(self, reason: str = "manual") -> dict:
        with self.lock:
            if self.scanning:
                return {"ok": False, "reason": "already-scanning"}
            self.scanning = True
        try:
            res = scan()
            with self.lock:
                self.docs = res["docs"]
                self.by_id = {d["id"]: d for d in self.docs}
                self.scanned_at = res["scanned_at"]
                self.seconds = res["seconds"]
                self.counts = res["counts"]
                self.roots = res["roots"]
                self.error = ""
            self._save()
            return {"ok": True, "count": len(self.docs), "seconds": self.seconds}
        except Exception as exc:  # noqa: BLE001
            with self.lock:
                self.error = str(exc)
            return {"ok": False, "error": str(exc)}
        finally:
            with self.lock:
                self.scanning = False

    def rescan_async(self, reason: str = "manual") -> None:
        with self.lock:
            if self.scanning:
                return
        threading.Thread(target=self.rescan, args=(reason,), daemon=True).start()

    # -- payload -----------------------------------------------------------
    def snapshot(self) -> dict:
        with self.lock:
            docs = list(self.docs)
            counts = dict(self.counts)
            return {
                "docs": docs,
                "meta": {
                    "count": len(docs),
                    "scannedAt": self.scanned_at,
                    "seconds": self.seconds,
                    "counts": counts,
                    "roots": list(self.roots),
                    "scanning": self.scanning,
                    "error": self.error,
                    "stale": bool(self.scanned_at and time.time() - self.scanned_at > 900),
                },
            }

    # -- actions -----------------------------------------------------------
    def open_doc(self, doc_id: str) -> dict:
        with self.lock:
            doc = self.by_id.get(doc_id)
        if not doc:
            return {"ok": False, "error": "文档不在索引里，请重新扫描"}
        path = doc["path"]
        if not os.path.isfile(path):
            with self.lock:
                self.by_id.pop(doc_id, None)
                self.docs = [d for d in self.docs if d["id"] != doc_id]
            self._save()
            return {"ok": False, "error": "文件已被移动或删除，已从索引移除"}
        try:
            os.startfile(path)  # noqa: S606 - 用户点击才执行
            return {"ok": True, "path": path}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}

    def reveal_doc(self, doc_id: str) -> dict:
        with self.lock:
            doc = self.by_id.get(doc_id)
        if not doc:
            return {"ok": False, "error": "not found"}
        path = doc["path"]
        try:
            import subprocess
            if os.path.isfile(path):
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            else:
                os.startfile(doc.get("dir") or os.path.dirname(path))
            return {"ok": True}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}
