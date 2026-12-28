"""Nova engine: scan → index → launch → self-heal."""
from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import threading
import time
import traceback

from . import model, paths, store, win32
from . import aggregate, library
from . import docs as docs_mod
from . import media as media_mod

CREATE_NO_WINDOW = 0x08000000
# 连控制台宿主（conhost）都不创建，避免个别机器上启动时闪一下黑框
DETACHED_PROCESS = 0x00000008

# 从"没有任何图标资源"的 exe 上取出来的那张 Windows 通用白页图标（256px PNG 的 md5）。
# 提取流程是确定的，所以同一张图每次编码出来的字节都一样，用它认「其实没取到图标」。
GENERIC_ICON_MD5 = "13036727b118e908c43a24845dbd0fb0"


def _log(msg: str) -> None:
    try:
        with open(paths.log_path(), "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


def _uninstall_string(name: str, exe: str, install_dir: str) -> str:
    """从注册表卸载项里找这条软件自己的卸载命令（名字或安装路径对得上才算）。"""
    try:
        import winreg
    except Exception:  # noqa: BLE001
        return ""
    roots = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    low_name = (name or "").strip().lower()
    low_dir = os.path.normcase(install_dir or "").rstrip("\\")
    for root, sub in roots:
        try:
            key = winreg.OpenKey(root, sub)
        except OSError:
            continue
        try:
            n = winreg.QueryInfoKey(key)[0]
        except OSError:
            continue
        for i in range(n):
            try:
                name_i = winreg.EnumKey(key, i)
                with winreg.OpenKey(key, name_i) as k:
                    def g(field):
                        try:
                            return str(winreg.QueryValueEx(k, field)[0] or "")
                        except OSError:
                            return ""

                    disp = g("DisplayName")
                    if not disp:
                        continue
                    loc = os.path.normcase(g("InstallLocation") or "").rstrip("\\")
                    hit = low_name and disp.strip().lower() == low_name
                    if not hit and loc and low_dir and (low_dir == loc or low_dir.startswith(loc + "\\")):
                        hit = True
                    if not hit:
                        continue
                    cmd = g("QuietUninstallString") or g("UninstallString")
                    if cmd:
                        return cmd
            except OSError:
                continue
    return ""


class Engine:
    def __init__(self) -> None:
        self.store = store.Store(paths.state_path())
        self.lock = threading.RLock()
        self.apps: list[dict] = []
        self.by_id: dict[str, dict] = {}
        self.revision = 0
        self.scanned_at = 0.0
        self.scan_seconds = 0.0
        self.scanning = False
        self.last_error = ""
        self.version_cache: dict = {}
        self._icon_locks: dict[str, threading.Lock] = {}
        self._icon_missing: int | None = None
        self._icon_repair: dict = {"running": False, "total": 0, "done": 0, "fixed": 0}
        self._stop = threading.Event()
        # 文档索引（Word/PPT/表格/PDF/文本）：只在用户打开「文档」时才真正扫描
        self.docs = docs_mod.DocIndex()
        # 图片 / 视频索引：同样按需扫描，缩略图请求到时才生成
        self.media = media_mod.MediaIndex()
        self._load_cache()

    # ------------------------------------------------------------------ cache
    def _load_cache(self) -> None:
        data = store.read_json(paths.cache_path(), {})
        apps = data.get("apps") or []
        if apps:
            self.apps = apps
            self.by_id = {a["id"]: a for a in apps}
            self.revision = int(data.get("revision") or 1)
            self.scanned_at = float(data.get("scanned_at") or 0)
            self.scan_seconds = float(data.get("scan_seconds") or 0)
            self.version_cache = data.get("versions") or {}
            _log(f"cache loaded: {len(apps)} apps")

    def _save_cache(self) -> None:
        with self.lock:
            payload = {
                "revision": self.revision,
                "scanned_at": self.scanned_at,
                "scan_seconds": self.scan_seconds,
                "apps": self.apps,
                "versions": self.version_cache,
            }
        store.write_json(paths.cache_path(), payload)

    # ------------------------------------------------------------------ scan
    def _collect(self) -> dict:
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "collect.ps1")
        if not os.path.isfile(script):
            meipass = getattr(sys, "_MEIPASS", "")
            for cand in (os.path.join(meipass, "collect.ps1"), os.path.join(meipass, "ps", "collect.ps1")):
                if cand and os.path.isfile(cand):
                    script = cand
                    break
        out = os.path.join(paths.data_dir(), "raw.json")
        # 上一次的结果先删掉：否则脚本没跑起来时会悄悄读到旧文件，扫描「成功」但
        # 数据是几天前的（表现为新装的软件不出现、图标怎么改都会被刷回去）。
        try:
            if os.path.isfile(out):
                os.remove(out)
        except OSError:
            pass
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 0
        ps = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32",
                          "WindowsPowerShell", "v1.0", "powershell.exe")
        if not os.path.isfile(ps):
            ps = "powershell.exe"
        # 注意：这里只能用 CREATE_NO_WINDOW。带上 DETACHED_PROCESS 时 powershell.exe
        # 拿不到控制台，会在 0.1 秒内静默退出、什么都不做（没有任何报错）。
        proc = subprocess.run(
            [ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-WindowStyle", "Hidden", "-File", script, "-OutPath", out],
            capture_output=True,
            creationflags=CREATE_NO_WINDOW,
            startupinfo=startup,
            timeout=180,
        )
        if not os.path.isfile(out):
            raise RuntimeError(f"采集失败: {proc.stderr.decode('utf-8', 'ignore')[:400]}")
        raw = store.read_json(out, None)
        if not raw:
            raise RuntimeError("采集结果为空")
        return raw

    def scan(self, reason: str = "manual") -> dict:
        with self.lock:
            if self.scanning:
                return {"ok": False, "reason": "already-scanning"}
            self.scanning = True
        started = time.time()
        try:
            raw = self._collect()
            apps, vcache = model.build_apps(raw, self.version_cache, want_version=win32.file_version)
            with self.lock:
                old = self.by_id
                self._diff(old, apps)
                self.apps = apps
                self.by_id = {a["id"]: a for a in apps}
                self.version_cache = vcache
                self.revision += 1
                self.scanned_at = time.time()
                self.scan_seconds = time.time() - started
                self.last_error = ""
                self._icon_missing = None
            self._save_cache()
            self._prune_icons()
            _log(f"scan({reason}) ok: {len(apps)} apps in {self.scan_seconds:.1f}s")
            return {"ok": True, "count": len(apps), "seconds": round(self.scan_seconds, 2)}
        except Exception as exc:  # noqa: BLE001
            self.last_error = str(exc)
            _log(f"scan({reason}) failed: {exc}\n{traceback.format_exc()}")
            return {"ok": False, "error": str(exc)}
        finally:
            with self.lock:
                self.scanning = False

    def scan_async(self, reason: str = "manual") -> None:
        t = threading.Thread(target=self.scan, args=(reason,), daemon=True)
        t.start()

    def _diff(self, old: dict, new: list[dict]) -> None:
        if not old:
            return  # first run: nothing to report
        new_by_id = {a["id"]: a for a in new}
        for app_id, app in new_by_id.items():
            prev = old.get(app_id)
            if not prev:
                if not app.get("low_value") and app.get("exists"):
                    self.store.add_event("added", app_id, app["name"], "", app.get("exe", ""))
                continue
            old_exe = (prev.get("exe") or "").lower()
            new_exe = (app.get("exe") or "").lower()
            if new_exe and old_exe and new_exe != old_exe:
                self.store.add_event("moved", app_id, app["name"], prev.get("exe") or "", app.get("exe") or "")
                self.store.record_path(app_id, app.get("exe") or "")
                _log(f"auto-updated path: {app['name']} {prev.get('exe')} -> {app.get('exe')}")
            elif prev.get("name") != app.get("name"):
                self.store.add_event("renamed", app_id, app["name"], prev.get("name") or "", app.get("name") or "")
                if app.get("exe"):
                    self.store.record_path(app_id, app.get("exe") or "")
        for app_id, prev in old.items():
            if app_id not in new_by_id and not prev.get("low_value"):
                self.store.add_event("removed", app_id, prev.get("name") or "", prev.get("exe") or "", "")

    def _prune_icons(self) -> None:
        """清掉过期图标，以及换了取图逻辑后不再被任何条目引用的孤儿缓存。"""
        cutoff = time.time() - 60 * 60 * 24 * 45
        recent = time.time() - 3600  # 别碰正在生成的图
        keep: set[str] = set()
        try:
            for app in self.apps:
                keep.add(self._icon_key(app, 256) + ".png")
        except Exception:  # noqa: BLE001
            keep = set()
        try:
            for name in os.listdir(paths.icon_dir()):
                p = os.path.join(paths.icon_dir(), name)
                if not os.path.isfile(p):
                    continue
                try:
                    mtime = os.path.getmtime(p)
                    if mtime < cutoff or (keep and name not in keep and mtime < recent):
                        os.remove(p)
                except OSError:
                    pass
        except OSError:
            pass

    # ------------------------------------------------------------------ watcher
    def _signature(self):
        count = 0
        newest = 0.0
        for root in (
            os.path.join(os.environ.get("ProgramData", ""), r"Microsoft\Windows\Start Menu\Programs"),
            os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
        ):
            if not os.path.isdir(root):
                continue
            for dirpath, _dirnames, filenames in os.walk(root):
                for fn in filenames:
                    if fn.lower().endswith(".lnk"):
                        count += 1
                        try:
                            newest = max(newest, os.path.getmtime(os.path.join(dirpath, fn)))
                        except OSError:
                            pass
        reg = 0
        try:
            import winreg

            for hive, sub in (
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            ):
                try:
                    with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ) as k:
                        n, _sub, _ = winreg.QueryInfoKey(k)
                        reg += n
                except OSError:
                    pass
        except Exception:
            pass
        return (count, round(newest, 0), reg)

    def _scan_plan(self) -> tuple[bool, int]:
        """用户设定：是否自动扫描 + 间隔秒数（最短 60s，避免用户把机器跑满）。"""
        s = self.store.data.get("settings") or {}
        auto = s.get("auto_scan", True) is not False
        try:
            interval = int(s.get("scan_interval") or 900)
        except (TypeError, ValueError):
            interval = 900
        return auto, max(60, interval)

    def start_watcher(self) -> None:
        """后台守护：只做两件轻活，别的时候完全睡着。

        ① 到了用户设定的间隔就扫一次；
        ② 没到间隔时每 30 秒只比对一次"安装指纹"（卸载表项数 + 安装目录最新时间戳），
           指纹变了才真扫——所以新装/更新过的软件会立刻出现，而代价只是读几个数字。
        关掉自动扫描后这个线程什么都不做（也不读指纹），CPU 与 IO 都是 0。
        """
        def loop():
            last_sig = None
            last_check = 0.0
            while not self._stop.wait(5):
                try:
                    auto, interval = self._scan_plan()
                    if not auto:
                        last_sig = None
                        continue
                    now = time.time()
                    if last_sig is None:
                        last_sig = self._signature()
                        last_check = now
                        continue
                    if now - self.scanned_at >= interval:
                        self.scan("periodic")
                        last_sig = self._signature()
                        last_check = time.time()
                        continue
                    if now - last_check >= 30:
                        last_check = now
                        sig = self._signature()
                        if sig != last_sig:
                            last_sig = sig
                            self._stop.wait(4)  # 让安装程序落盘
                            self.scan("watch")
                            last_sig = self._signature()
                except Exception:
                    pass

        threading.Thread(target=loop, daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    # ------------------------------------------------------------------ icons
    def _icon_key(self, app: dict, size: int = 256) -> str:
        raw_key = f"v12|{app.get('icon_spec','')}|{app.get('exe','')}|{app.get('aumid','')}|{app.get('lnk','')}|{app.get('name','')}|{size}"
        return hashlib.sha1(raw_key.encode("utf-8", "ignore")).hexdigest()[:16]

    @staticmethod
    def _fb_dir() -> str:
        d = os.path.join(paths.icon_dir(), ".fb")
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass
        return d

    def _mark_fallback(self, key: str, fallback: bool) -> None:
        """记一笔"这枚图标是字母兜底"：修复功能据此知道该去重新找谁。"""
        marker = os.path.join(self._fb_dir(), key + ".flag")
        try:
            if fallback:
                if not os.path.exists(marker):
                    with open(marker, "w", encoding="ascii") as f:
                        f.write("1")
            elif os.path.exists(marker):
                os.remove(marker)
        except OSError:
            pass

    @staticmethod
    def _blank_png(path: str) -> bool:
        """335 字节左右的 256×256 全透明图 = 之前抽失败的残渣，不能当缓存用。"""
        try:
            if os.path.getsize(path) < 420:
                return True
        except OSError:
            return True
        return False

    @staticmethod
    def _is_generic_icon(img) -> bool:
        try:
            buf = io.BytesIO()
            img.save(buf, "PNG")
            return hashlib.md5(buf.getvalue()).hexdigest() == GENERIC_ICON_MD5
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _dir_norm(path: str) -> str:
        return (path or "").strip().strip('"').rstrip("\\/").lower()

    def _sibling_icon_specs(self, app: dict) -> list[str]:
        """同一安装目录下别的条目登记的图标资源（.ico/.icl/.png）。

        典型例子：Git 的 bin\\git.exe 本身不带图标资源，可同目录的 Git Bash 条目
        登记着 mingw64\\share\\git\\git-for-windows.ico，直接借过来就行。
        """
        base = self._dir_norm(app.get("install_dir") or "")
        if not base:
            exe = (app.get("exe") or "").strip()
            base = self._dir_norm(os.path.dirname(exe)) if exe else ""
        if not base:
            return []
        out: list[str] = []
        for other in self.apps:
            if other is app:
                continue
            spec = (other.get("icon_spec") or "").strip().strip('"')
            if not spec:
                continue
            path = spec.split(",")[0].strip().strip('"')
            ext = os.path.splitext(path)[1].lower()
            if ext not in (".ico", ".icl", ".png"):
                continue
            odir = self._dir_norm(other.get("install_dir") or os.path.dirname(path))
            # 同一个安装目录，或同一条软件线（父目录相同）
            if odir == base or (base and (odir.startswith(base + "\\") or base.startswith(odir + "\\"))):
                if spec not in out:
                    out.append(spec)
        return out[:6]

    def _dir_ico_files(self, app: dict) -> list[str]:
        base = self._dir_norm(app.get("install_dir") or "")
        if not base:
            exe = (app.get("exe") or "").strip()
            base = self._dir_norm(os.path.dirname(exe)) if exe else ""
        if not base or not os.path.isdir(base):
            return []
        found: list[tuple[int, str]] = []
        try:
            for root, dirs, files in os.walk(base):
                depth = root[len(base):].count(os.sep)
                if depth > 2:
                    dirs[:] = []
                    continue
                for fn in files:
                    if not fn.lower().endswith((".ico", ".icl")):
                        continue
                    p = os.path.join(root, fn)
                    try:
                        size = os.path.getsize(p)
                    except OSError:
                        continue
                    if 2000 <= size <= 4 * 1024 * 1024:
                        found.append((size, p))
                if len(found) > 40:
                    break
        except OSError:
            return []
        found.sort(key=lambda t: -t[0])
        return [p for _, p in found[:5]]

    def _icon_rescue(self, app: dict, img, size: int):
        """取到的其实是 Windows 通用白页图标时，换个来源再试一次。

        顺序：同目录其它条目登记的图标资源 → 安装目录里现成的 .ico 文件。
        """
        if img is None or not self._is_generic_icon(img):
            return img
        for spec in self._sibling_icon_specs(app):
            try:
                other = win32.extract_icon(spec, "", "", size, "")
            except Exception:  # noqa: BLE001
                other = None
            if other is not None and not self._is_generic_icon(other):
                return win32.ensure_contrast(other, size)
        for path in self._dir_ico_files(app):
            try:
                other = win32.extract_icon(path + ",0", "", "", size, "")
            except Exception:  # noqa: BLE001
                other = None
            if other is not None and not self._is_generic_icon(other):
                return win32.ensure_contrast(other, size)
        return img

    def icon_file(self, app: dict, size: int = 256) -> str:
        key = self._icon_key(app, size)
        f = os.path.join(paths.icon_dir(), f"{key}.png")
        if os.path.isfile(f) and not self._blank_png(f):
            return f
        lock = self._icon_locks.setdefault(key, threading.Lock())
        with lock:
            if os.path.isfile(f) and not self._blank_png(f):
                return f
            try:
                img = win32.extract_icon(
                    app.get("icon_spec") or "",
                    app.get("exe") or "",
                    app.get("aumid") or "",
                    size,
                    app.get("lnk") or "",
                )
            except Exception as exc:  # noqa: BLE001
                _log(f"icon error {app.get('name')}: {exc}")
                img = None
            # 常规提取没结果 → 换"掘地三尺"那套；还不行才字母兜底
            if img is None:
                try:
                    img = win32.extract_icon_deep(
                        app.get("icon_spec") or "",
                        app.get("exe") or "",
                        app.get("aumid") or "",
                        size,
                        app.get("lnk") or "",
                        app.get("install_dir") or "",
                    )
                except Exception:  # noqa: BLE001
                    img = None
            if img is not None:
                img = self._icon_rescue(app, img, size)
                if img is not None and self._is_generic_icon(img):
                    img = None  # 救不回来就别把白页图标端出去，交给字母兜底
            if img is not None:
                img = win32.ensure_contrast(img, size)
            fallback = img is None
            if img is None:
                if (app.get("kind") or "") == "folder":
                    img = win32.folder_icon(size)
                if img is None:
                    img = win32.fallback_tile(app.get("name") or "?", size)
            try:
                img.save(f, "PNG")
            except Exception:
                pass
            self._mark_fallback(key, fallback)
            if fallback:
                self._icon_missing = None
        return f

    def icons_to_fix(self) -> int:
        if self._icon_missing is None:
            fb = self._fb_dir()
            n = 0
            for app in self.apps:
                if os.path.isfile(os.path.join(fb, self._icon_key(app) + ".flag")):
                    n += 1
            self._icon_missing = n
        return self._icon_missing

    def _seed_fallback_markers(self) -> int:
        """（保留给诊断脚本用）逐字节比对旧缓存里哪些是字母兜底图。

        成本高（要重新渲染 362 张兜底图，约 40s），启动时**绝不调用**；
        新写入的图标一律在落盘时就打标记，所以这个函数只在需要考古时手动跑。
        """
        fb = self._fb_dir()
        try:
            if os.listdir(fb):
                return 0
        except OSError:
            return 0
        import io

        marked = 0
        for app in list(self.apps):
            key = self._icon_key(app, 256)
            path = os.path.join(paths.icon_dir(), f"{key}.png")
            if not os.path.isfile(path):
                continue
            try:
                with open(path, "rb") as fh:
                    cur = fh.read()
                buf = io.BytesIO()
                win32.fallback_tile(app.get("name") or "?", 256).save(buf, "PNG")
                if cur == buf.getvalue():
                    self._mark_fallback(key, True)
                    marked += 1
            except Exception:  # noqa: BLE001
                continue
        self._icon_missing = None
        if marked:
            _log(f"icon markers seeded: {marked}")
        return marked

    def repair_icons(self, ids: list[str] | None = None, redo_all: bool = False) -> dict:
        """重新提取图标：指定 app / 所有字母兜底的条目 / 全部（redo_all）。"""
        with self.lock:
            if self._icon_repair.get("running"):
                return {"ok": False, "reason": "running", "state": dict(self._icon_repair)}
        fb = self._fb_dir()
        want = set(ids or [])
        with self.lock:
            if want:
                targets = [a for a in self.apps if a["id"] in want]
            elif redo_all:
                targets = list(self.apps)
            else:
                targets = [a for a in self.apps if os.path.isfile(os.path.join(fb, self._icon_key(a) + ".flag"))]
            self._icon_repair = {"running": True, "total": len(targets), "done": 0, "fixed": 0}
        self._icon_missing = None

        def work():
            fixed = 0
            try:
                for app in targets:
                    key = self._icon_key(app, 256)
                    path = os.path.join(paths.icon_dir(), f"{key}.png")
                    img = None
                    try:
                        img = win32.extract_icon_deep(
                            app.get("icon_spec") or "",
                            app.get("exe") or "",
                            app.get("aumid") or "",
                            256,
                            app.get("lnk") or "",
                            app.get("install_dir") or "",
                        )
                    except Exception as exc:  # noqa: BLE001
                        _log(f"icon repair error {app.get('name')}: {exc}")
                    if img is not None:
                        img = win32.ensure_contrast(img, 256)
                        try:
                            img.save(path, "PNG")
                            self._mark_fallback(key, False)
                            fixed += 1
                        except Exception:  # noqa: BLE001
                            pass
                    else:
                        # 还是取不到：至少别留一张全透明的空图，换成字标并打标记，
                        # 下一次「修复图标」才会继续找它。
                        try:
                            tile = win32.folder_icon(256) if (app.get("kind") or "") == "folder" else None
                            if tile is None:
                                tile = win32.fallback_tile(app.get("name") or "?", 256)
                            tile.save(path, "PNG")
                        except Exception:  # noqa: BLE001
                            pass
                        self._mark_fallback(key, True)
                    with self.lock:
                        self._icon_repair["done"] += 1
                        self._icon_repair["fixed"] = fixed
            finally:
                with self.lock:
                    self._icon_repair["running"] = False
                    if fixed:
                        self.revision += 1
                    self._icon_missing = None
                _log(f"icon repair: {fixed}/{len(targets)} fixed")

        threading.Thread(target=work, daemon=True).start()
        return {"ok": True, "started": True, "total": len(targets), "state": dict(self._icon_repair)}

    # ------------------------------------------------------------------ launch
    def _app_paths_lookup(self, exe_name: str) -> str:
        try:
            import winreg
        except Exception:
            return ""
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for sub in (
                rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}",
                rf"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}",
            ):
                try:
                    with winreg.OpenKey(hive, sub) as k:
                        val, _ = winreg.QueryValueEx(k, "")
                        val = (val or "").strip().strip('"')
                        if val and os.path.isfile(val):
                            return val
                except OSError:
                    continue
        return ""

    def _repair(self, app: dict) -> dict:
        """Find the app again after an update/rename/move.

        返回 {"state": "healed" | "choice" | "missing", "candidates": [...]}。
        快捷方式与注册表是唯一答案，可以直接用；按文件名满盘找时同名 exe 往往不止
        一个（正式版和便携版经常同名），这时不替用户拍板，把完整路径列出来让他选。
        """
        old_exe = app.get("exe") or ""
        # 1) the Start Menu shortcut knows the truth
        lnk = app.get("lnk") or ""
        if lnk and os.path.isfile(lnk):
            info = win32.read_lnk_info(lnk)
            target = (info or {}).get("target") or ""
            if target and os.path.isfile(target):
                self._apply_move(app, target, info)
                return {"state": "healed", "candidates": [target]}
        # 2) App Paths registry by file name
        base = os.path.basename(old_exe) if old_exe else ""
        if base:
            found = self._app_paths_lookup(base)
            if found:
                self._apply_move(app, found)
                return {"state": "healed", "candidates": [found]}
        # 3) look for the same exe name around the old location, then in the usual places
        if base:
            roots: list[str] = []
            if old_exe:
                parent = os.path.dirname(old_exe)
                roots.append(os.path.dirname(parent))  # e.g. C:\Program Files\Adobe
                roots.append(parent)
                drive = os.path.splitdrive(old_exe)[0] + "\\"
                roots.append(drive)
            for env in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData"):
                p = os.environ.get(env)
                if p:
                    roots.append(p)
            local = os.environ.get("LOCALAPPDATA")
            if local:
                roots.append(os.path.join(local, "Programs"))
            hits = win32.search_exe_all(base, roots, max_depth=5, time_budget=4.0)
            # 去重（大小写/短路径不同但指向同一个文件的情况）
            uniq: list[str] = []
            seenkeys = set()
            for h in hits:
                k = os.path.normcase(os.path.abspath(h))
                if k in seenkeys:
                    continue
                seenkeys.add(k)
                uniq.append(h)
            if len(uniq) == 1:
                self._apply_move(app, uniq[0])
                return {"state": "healed", "candidates": uniq}
            if len(uniq) > 1:
                # 顺手把「旧目录还在、只是 exe 换了名字」这类情况排在前面
                old_dir = os.path.normcase(os.path.dirname(old_exe))
                uniq.sort(key=lambda p: (os.path.normcase(os.path.dirname(p)) != old_dir, p.lower()))
                return {"state": "choice", "candidates": uniq}
        return {"state": "missing", "candidates": []}

    def relink(self, app_id: str, exe: str) -> dict:
        """用户从候选里挑定路径后写回记录。只在文件真的存在时接受。"""
        path = (exe or "").strip().strip('"')
        if not path or not os.path.isfile(path):
            return {"ok": False, "error": "这个路径已经不存在了"}
        with self.lock:
            app = self.by_id.get(app_id)
        if not app:
            return {"ok": False, "error": "找不到该条目"}
        self._apply_move(app, path)
        return {"ok": True, "exe": path}

    def _apply_move(self, app: dict, new_exe: str, lnk_info: dict | None = None) -> None:
        old = app.get("exe") or ""
        app["exe"] = new_exe
        app["exists"] = True
        app["install_dir"] = os.path.dirname(new_exe)
        app["icon_spec"] = (lnk_info or {}).get("icon") or new_exe
        self._icon_missing = None
        if lnk_info:
            app["args"] = lnk_info.get("args") or app.get("args") or ""
            app["cwd"] = lnk_info.get("cwd") or app.get("cwd") or ""
        with self.lock:
            self.revision += 1
        self.store.add_event("healed", app["id"], app.get("name") or "", old, new_exe)
        self.store.record_path(app["id"], new_exe)
        self._save_cache()
        _log(f"healed {app.get('name')}: {old} -> {new_exe}")

    def _name_of(self, entry_id: str) -> str:
        try:
            return aggregate.name_of(entry_id)
        except Exception:  # noqa: BLE001
            return ""

    # ------------------------------------------------------------ 聚合动作
    def open_terminal(self, folder: str = "") -> dict:
        """在此处打开终端：优先 Windows Terminal，没有就退 cmd。"""
        d = folder if folder and os.path.isdir(folder) else os.path.expanduser("~")
        cands = [
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WindowsApps", "wt.exe"),
            os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "wt.exe"),
        ]
        for wt in cands:
            if os.path.isfile(wt):
                if win32.shell_execute(wt, '-d "%s"' % d) > 32:
                    return {"ok": True, "mode": "wt", "cwd": d}
        res = win32.shell_execute(os.environ.get("COMSPEC", "cmd.exe"), '/k cd /d "%s"' % d)
        return {"ok": res > 32, "mode": "cmd", "cwd": d}

    def copy_path(self, app_id: str) -> str:
        with self.lock:
            app = self.by_id.get(app_id)
        if not app:
            return ""
        return app.get("exe") or app.get("install_dir") or ""

    def uninstall(self, app_id: str) -> dict:
        with self.lock:
            app = self.by_id.get(app_id)
        if not app:
            return {"ok": False, "error": "找不到该条目"}
        cmd = _uninstall_string(app.get("name") or "", app.get("exe") or "",
                               app.get("install_dir") or "")
        if not cmd:
            return {"ok": False, "error": "注册表里没有登记卸载命令"}
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        subprocess.Popen(cmd, shell=True, creationflags=CREATE_NO_WINDOW, startupinfo=si)
        return {"ok": True, "cmd": cmd}

    def launch(self, app_id: str, admin: bool = False) -> dict:
        # 聚合条目（网页 / 文件夹 / 命令 / 场景 / Steam 库游戏）：统一交给 aggregate 分派
        if app_id.startswith(aggregate.LIB_PREFIX) or app_id.startswith(aggregate.STM_PREFIX):
            res = aggregate.launch(app_id)
            if res.get("ok"):
                try:
                    self.store.record_launch(app_id, self._name_of(app_id))
                except Exception:  # noqa: BLE001
                    pass
            return res
        with self.lock:
            app = self.by_id.get(app_id)
        if not app:
            return {"ok": False, "error": "未找到该应用，请重新扫描"}
        if admin:
            return self._launch_admin(app)

        healed = False
        if app.get("kind") == "uwp" and app.get("aumid"):
            return self._run(app, "explorer.exe", f'shell:AppsFolder\\{app["aumid"]}', "", healed=False)

        exe = app.get("exe") or ""
        if exe and os.path.isfile(exe):
            return self._run(app, exe, app.get("args") or "", app.get("cwd") or os.path.dirname(exe))

        # path is gone: try to heal before bothering the user
        rep = self._repair(app)
        exe = app.get("exe") or ""
        if rep.get("state") == "healed" and exe and os.path.isfile(exe):
            return self._run(app, exe, app.get("args") or "", app.get("cwd") or os.path.dirname(exe), healed=True)
        if rep.get("state") == "choice":
            cands = [c for c in (rep.get("candidates") or []) if os.path.isfile(c)]
            if len(cands) == 1:
                self._apply_move(app, cands[0])
                return self._run(app, cands[0], app.get("args") or "",
                                 app.get("cwd") or os.path.dirname(cands[0]), healed=True)
            return {
                "ok": False,
                "needsPick": True,
                "appId": app_id,
                "name": app.get("name") or "",
                "old": app.get("exe") or app.get("install_dir") or "",
                "candidates": cands,
                "error": "找到多个同名程序，请选一个",
            }

        lnk = app.get("lnk") or ""
        if lnk and os.path.isfile(lnk):
            info = win32.read_lnk_info(lnk) or {}
            target = info.get("target") or ""
            if target and os.path.isfile(target):
                return self._run(app, lnk, "", "", healed=True)
        if app.get("kind") == "folder" and app.get("install_dir") and os.path.isdir(app["install_dir"]):
            win32.open_containing_folder(app["install_dir"])
            return {"ok": True, "mode": "folder", "note": "该程序没有可执行入口，已打开安装目录"}

        return {
            "ok": False,
            "error": "启动路径已失效，且未能自动定位到新位置",
            "detail": app.get("exe") or app.get("install_dir") or "",
        }

    def _launch_admin(self, app: dict) -> dict:
        """以管理员身份启动：走 ShellExecute 的 runas 动作，由系统弹 UAC。"""
        exe = app.get("exe") or ""
        target = exe if exe and os.path.isfile(exe) else (app.get("lnk") or "")
        if not target or not os.path.isfile(target):
            return {"ok": False, "error": "该条目没有可提升权限的可执行文件"}
        params = (app.get("args") or "") if target == exe else ""
        cwd = (app.get("cwd") or os.path.dirname(target)) if target == exe else ""
        res = win32.shell_execute(target, params, cwd, verb="runas")
        if res == 5:
            return {"ok": False, "error": "系统拒绝了提权请求"}
        if res == 1223:
            return {"ok": False, "error": "已取消管理员授权"}
        if res <= 32:
            return {"ok": False, "error": f"以管理员启动失败（ShellExecute={res}）", "detail": target}
        self.store.record_launch(app["id"], app.get("name") or "")
        return {"ok": True, "mode": "admin", "path": target, "note": "已请求管理员权限"}

    def _run(self, app: dict, target: str, params: str, cwd: str, healed: bool = False) -> dict:
        res = win32.shell_execute(target, params, cwd)
        if res <= 32 and res == 5:  # ERROR_ACCESS_DENIED -> needs elevation
            res = win32.shell_execute(target, params, cwd, verb="runas")
        if res <= 32:
            return {"ok": False, "error": f"启动失败（ShellExecute={res}）", "detail": target}
        self.store.record_launch(app["id"], app.get("name") or "")
        return {
            "ok": True,
            "mode": app.get("kind") or "win32",
            "path": target,
            "healed": bool(healed),
            "note": "启动路径已自动更新" if healed else "",
        }

    # ------------------------------------------------------------------ payload
    def snapshot(self) -> dict:
        launches = self.store.launches()
        hidden = set(self.store.data.get("hidden") or [])
        pins = set(self.store.data.get("pins") or [])
        out = []
        with self.lock:
            apps = list(self.apps)
            revision = self.revision
            scanning = self.scanning
            scanned_at = self.scanned_at
            scan_seconds = self.scan_seconds
        overrides = self.store.data.get("cat_override") or {}
        for a in apps:
            rec = launches.get(a["id"]) or {}
            item = {
                "id": a["id"],
                "name": a["name"],
                "exe": a.get("exe") or "",
                "lnk": a.get("lnk") or "",
                "kind": a.get("kind") or "win32",
                "section": a.get("section") or "apps",
                "category": overrides.get(a["id"]) or a.get("category") or "其他",
                "version": a.get("version") or "",
                "publisher": a.get("publisher") or "",
                "installDir": a.get("install_dir") or "",
                "sources": a.get("sources") or [],
                "exists": bool(a.get("exists")),
                "lowValue": bool(a.get("low_value")),
                "variants": a.get("variants") or [],
                "desc": a.get("desc") or "",
                "pinned": a["id"] in pins,
                "hidden": a["id"] in hidden,
                "count": int(rec.get("count") or 0),
                "last": int(rec.get("last") or 0),
                "icon": f"/api/icon?id={a['id']}",
            }
            out.append(item)
        # 聚合条目：自己攒的网页/文件夹/命令/场景 + Steam 库里的游戏，和软件一起排队
        extra = []
        try:
            extra = aggregate.library_entries(pins, hidden, launches)
        except Exception as exc:  # noqa: BLE001
            _log(f"library entries failed: {exc}")
        try:
            extra += aggregate.steam_entries(apps, pins, hidden, launches)
        except Exception as exc:  # noqa: BLE001
            _log(f"steam entries failed: {exc}")
        out.extend(extra)
        cats: dict[str, int] = {}
        uninstall_count = 0
        for item in out:
            if item["hidden"] or (item["lowValue"] and not self.store.data["settings"].get("show_low_value")):
                continue
            if item["section"] == "uninstall":
                uninstall_count += 1
                continue
            cats[item["category"]] = cats.get(item["category"], 0) + 1
        return {
            "apps": out,
            "meta": {
                "revision": revision,
                "scanning": scanning,
                "scannedAt": int(scanned_at),
                "scanSeconds": round(scan_seconds, 1),
                "total": len(out),
                "visible": sum(cats.values()),
                "uninstall": uninstall_count,
                "categories": cats,
                "error": self.last_error,
                "iconsToFix": self.icons_to_fix(),
                "iconRepair": dict(self._icon_repair),
                "dataDir": paths.data_dir(),
            },
            "state": {
                "settings": self.store.data["settings"],
                "pins": sorted(pins),
                "hidden": sorted(hidden),
                "events": (self.store.data.get("events") or [])[:12],
                "history": self.store.data.get("history") or {},
                "custom": self.store.custom(),
                "library": _lib_summary(),
            },
        }


def _lib_summary() -> dict:
    try:
        return aggregate.summary(set())
    except Exception as exc:  # noqa: BLE001
        _log(f"library summary failed: {exc}")
        return {"count": 0, "kinds": {}, "tags": [], "steam": 0, "files": {}}
