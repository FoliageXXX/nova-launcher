"""文档索引：把本机的 Word / PPT / Excel / PDF / 文本 收进 Nova 统一管理。

设计取向（用户对性能极敏感）：
  * 纯标准库 os.scandir 遍历，不用 COM、不读文件内容，只读目录项属性；
  * 覆盖范围不再只是「桌面/文档/下载」：所有固定磁盘的根也会扫，
    但系统目录、程序目录、缓存目录一律跳过，深度与总量、时间都有上限；
  * 扫描在后台线程里跑，边扫边把结果交给界面（不会等到最后一次性砸进来）；
  * 结果落 docs.json，启动时直接读缓存，只有在用户打开「文档」或手动重扫时才真扫。
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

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

# 这些目录名一律不进去：缓存、依赖、系统、程序安装目录
SKIP_DIRS = {
    "appdata", "node_modules", ".git", ".svn", ".hg", "__pycache__", ".idea", ".vscode",
    "$recycle.bin", "$windows.~bt", "$windows.~ws", "system volume information",
    "windows", "windows.old", "recovery", "config.msi", "msocache",
    "program files", "program files (x86)", "programdata", "windowsapps",
    "temp", "tmp", "cache", "caches", "logs",
    "bin", "obj", "debug", "release", "packages", ".nuget", ".gradle", ".m2",
    "windowspowershell", "powershell", "wsl",  # 系统脚本日志不是用户文档
    "driverstore", "installer", "softwaredistribution", "winsxs",
    # 游戏库：里面成堆的许可协议 PDF 与配置表，扫进来只会把真正的文档挤下去
    "steamapps", "steamlibrary", "epicgames",
    # 聊天软件自己的数据库与临时目录（收到的文件在 FileRecv 里，照收）
    "nt_temp", "nt_qq", "nt_db", "nt_data",
    # 浏览器/内核对外的缓存目录
    "gpucache", "code cache", "service worker", "webcache", "crashpad",
    "blob_storage", "indexeddb", "local storage", "session storage",
}

MAX_FILES = 20000         # 总上限，超过就停（保证最坏情况也可控）
MAX_TEXT = 1800           # 纯文本太多了：全盘到处是日志与配置，给个单独上限
MAX_DEPTH = 8             # 用户目录深度上限
MAX_DEPTH_DRIVE = 6       # 整盘根目录的深度上限（再深就是代码仓库/资料库了）
MAX_SECONDS = 45.0        # 时间上限，到点就收工，先给用户已经扫到的

# 老式用户目录留下的联接点/兼容名：指回 AppData，进去就是一堆程序配置
LEGACY_LINKS = {
    "local settings", "application data", "my documents", "recent", "templates",
    "cookies", "nethood", "printhood", "sendto", "start menu", "历史记录",
    "「开始」菜单", "我的文档",
}
FILE_ATTRIBUTE_REPARSE_POINT = 0x400


def _fixed_drives() -> list[str]:
    """所有固定磁盘的根（U 盘、光驱不算，避免插拔设备被拖进来）。"""
    try:
        import ctypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        mask = int(k32.GetLogicalDrives())
        out = []
        for i in range(26):
            if not (mask >> i) & 1:
                continue
            root = chr(65 + i) + ":\\"
            # DRIVE_FIXED = 3
            if int(k32.GetDriveTypeW(ctypes.c_wchar_p(root))) == 3:
                out.append(root)
        return out
    except Exception:  # noqa: BLE001
        return []


def _known_roots() -> list[tuple[str, str, int]]:
    """(显示名, 绝对路径, 深度上限)：先用户自己的常用目录，再各固定盘根。"""
    home = os.path.expanduser("~")
    out: list[tuple[str, str, int]] = []
    for label, rel in (
        ("桌面", "Desktop"),
        ("文档", "Documents"),
        ("下载", "Downloads"),
        ("OneDrive", os.path.join("OneDrive", "Documents")),
        ("OneDrive 桌面", os.path.join("OneDrive", "Desktop")),
    ):
        p = os.path.join(home, rel)
        if os.path.isdir(p):
            out.append((label, p, MAX_DEPTH))
    # 用户可能把资料放在别的盘：读一下常见盘符的「文档」目录
    for drive in ("D:", "E:", "F:", "G:"):
        for rel in ("文档", "Documents", "资料", "文件"):
            p = os.path.join(drive + os.sep, rel)
            if os.path.isdir(p):
                out.append((drive + " " + rel, p, MAX_DEPTH))
    # 去重（OneDrive 与本地目录可能是同一个）
    seen, uniq = set(), []
    for label, p, depth in out:
        key = os.path.normcase(os.path.abspath(p))
        if key in seen:
            continue
        seen.add(key)
        uniq.append((label, p, depth))
    # 其余空间交给整盘：只扫固定盘，跳过上面已经覆盖过的目录
    for root in _fixed_drives():
        uniq.append((root[:2] + " 盘", root, MAX_DEPTH_DRIVE))
    return uniq


def _doc_id(path: str) -> str:
    return hashlib.sha1(os.path.normcase(path).encode("utf-8", "ignore")).hexdigest()[:14]


def _inside(path: str, roots: list[str]) -> bool:
    norm = os.path.normcase(path)
    for r in roots:
        if norm == r or norm.startswith(r + os.sep):
            return True
    return False


def _is_link(entry) -> bool:
    """联接点 / 符号链接：一旦进去就绕开了跳过表，还可能无限套娃。"""
    try:
        st = entry.stat(follow_symlinks=False)
    except OSError:
        return True
    return bool(getattr(st, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT)


def _iter_dir(root: str, deadline: float, depth_limit: int, visited: set[str],
              covered: list[str], skip_covered: bool):
    stack = [(root, 0)]
    while stack:
        if time.time() > deadline:
            return
        cur, depth = stack.pop()
        key = os.path.normcase(cur)
        if key in visited:
            continue
        visited.add(key)
        try:
            it = os.scandir(cur)
        except OSError:
            continue
        with it:
            for entry in it:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if depth + 1 > depth_limit:
                            continue
                        name = entry.name
                        low = name.lower()
                        if name.startswith(".") or low in SKIP_DIRS or low in LEGACY_LINKS:
                            continue
                        if _is_link(entry):
                            continue
                        # 整盘扫描时，已经由独立根目录扫过的那几棵树不再重复走
                        if skip_covered and _inside(entry.path, covered):
                            continue
                        stack.append((entry.path, depth + 1))
                    elif entry.is_file(follow_symlinks=False):
                        yield entry
                except OSError:
                    continue


def scan(limit: int = MAX_FILES, progress=None) -> dict:
    """把本机的文档收一遍：按顶层目录分给线程池并行走，谁先扫完谁先交。

    单线程 os.scandir 在几百万个文件的盘上太慢（一个盘一层层走下来光目录就要几十秒），
    这里 8 条腿一起跑，墙钟时间能砍掉大半；总量、深度和时间仍各有上限。
    """
    started = time.time()
    deadline = started + MAX_SECONDS
    seen: dict[str, dict] = {}
    lock = threading.Lock()
    stop = threading.Event()
    roots = _known_roots()
    # 先把「用户目录」这几棵树的路径记下来，整盘扫描时跳过它们（盘符根不能算进去，
    # 否则整盘下每个子目录都被判成已覆盖，等于什么都没扫）
    covered = [os.path.normcase(p) + os.sep for _l, p, _d in roots if len(p) > 3]
    data_dir = os.path.normcase(paths.data_dir()) + os.sep
    texts = 0
    beat = [0.0]

    def publish() -> None:
        if not progress:
            return
        with lock:
            snap = sorted(seen.values(), key=lambda d: d["mtime"], reverse=True)
        try:
            progress(snap)
        except Exception:  # noqa: BLE001
            pass

    def keep(entry, label, drive_scan) -> None:
        nonlocal texts
        if stop.is_set() or time.time() > deadline:
            stop.set()
            return
        name = entry.name
        dot = name.rfind(".")
        if dot <= 0:
            return
        ext = name[dot + 1:].lower()
        kind = KIND_OF_EXT.get(ext)
        if not kind:
            return
        # 纯文本全盘到处是日志与配置：只在用户自己的桌面/文档/下载里收，
        # 整盘扫描一律跳过，免得 txt 把 PDF 和表格挤出名额
        if kind == "text":
            if drive_scan or texts >= MAX_TEXT:
                return
            texts += 1
        path = entry.path
        if data_dir in os.path.normcase(path):
            return
        try:
            st = entry.stat(follow_symlinks=False)
        except OSError:
            return
        item = {
            "id": _doc_id(path),
            "name": name[:dot] if dot > 0 else name,
            "ext": ext,
            "kind": kind,
            "path": path,
            "dir": os.path.dirname(path),
            "size": int(st.st_size),
            "mtime": int(st.st_mtime),
            "root": label,
        }
        with lock:
            seen[item["id"]] = item
            full = len(seen) >= limit
        if full:
            stop.set()
        now = time.time()
        if now - beat[0] > 1.2:
            beat[0] = now
            publish()

    def walk(seed: str, base_depth: int, depth_limit: int, label: str, drive_scan: bool) -> None:
        stack = [(seed, base_depth)]
        while stack and not stop.is_set():
            if time.time() > deadline:
                stop.set()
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
                            if depth + 1 > depth_limit:
                                continue
                            low = entry.name.lower()
                            if entry.name.startswith(".") or low in SKIP_DIRS or low in LEGACY_LINKS:
                                continue
                            if _is_link(entry):
                                continue
                            if drive_scan and _inside(entry.path, covered):
                                continue
                            stack.append((entry.path, depth + 1))
                        elif entry.is_file(follow_symlinks=False):
                            keep(entry, label, drive_scan)
                    except OSError:
                        continue

    # 每个根只自己列一层，子目录全部交给线程池：一个盘根下几十个目录可以同时走
    jobs: list[tuple] = []
    for label, root, depth_limit in roots:
        drive_scan = root[1:3] == ":\\" and len(root) <= 3
        try:
            top = os.scandir(root)
        except OSError:
            continue
        with top:
            for entry in top:
                try:
                    if entry.is_file(follow_symlinks=False):
                        keep(entry, label, drive_scan)
                        continue
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                    if depth_limit < 1:
                        continue
                    low = entry.name.lower()
                    if entry.name.startswith(".") or low in SKIP_DIRS or low in LEGACY_LINKS:
                        continue
                    if _is_link(entry):
                        continue
                    if drive_scan and _inside(entry.path, covered):
                        continue
                    jobs.append((entry.path, 1, depth_limit, label, drive_scan))
                except OSError:
                    continue

    if jobs and not stop.is_set():
        with ThreadPoolExecutor(max_workers=8) as pool:
            pending = [pool.submit(walk, *job) for job in jobs]
            while pending:
                if stop.is_set() or time.time() > deadline:
                    stop.set()
                    break
                time.sleep(0.12)
                pending = [f for f in pending if not f.done()]
                if time.time() - beat[0] > 1.2:
                    beat[0] = time.time()
                    publish()

    docs = sorted(seen.values(), key=lambda d: d["mtime"], reverse=True)
    counts: dict[str, int] = {}
    for d in docs:
        counts[d["kind"]] = counts.get(d["kind"], 0) + 1
    return {
        "docs": docs,
        "scanned_at": int(time.time()),
        "seconds": round(time.time() - started, 2),
        "roots": [{"label": lb, "path": p} for lb, p, _d in roots],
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
        self.progress = 0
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
    def _publish(self, docs: list[dict]) -> None:
        """扫描中途把已经拿到的结果交给界面：先能看，再慢慢补全。"""
        counts: dict[str, int] = {}
        for d in docs:
            counts[d["kind"]] = counts.get(d["kind"], 0) + 1
        with self.lock:
            self.docs = docs
            self.by_id = {d["id"]: d for d in docs}
            self.counts = counts
            self.progress = len(docs)

    def rescan(self, reason: str = "manual") -> dict:
        with self.lock:
            if self.scanning:
                return {"ok": False, "reason": "already-scanning"}
            self.scanning = True
            self.progress = 0
        try:
            res = scan(progress=self._publish)
            with self.lock:
                self.docs = res["docs"]
                self.by_id = {d["id"]: d for d in self.docs}
                self.scanned_at = res["scanned_at"]
                self.seconds = res["seconds"]
                self.counts = res["counts"]
                self.roots = res["roots"]
                self.progress = len(self.docs)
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
                    "progress": self.progress,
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
