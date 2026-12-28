"""Local HTTP API + static server."""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import license as lic
from . import aggregate, library, localsearch, steamlib
from . import desk
from . import fsview
from . import audiofix
from . import audioprobe
from . import hifi
from . import media as media_mod
from . import meta, paths, shellrun, storage, update as updater, win32
from . import changelog

_MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".ico": "image/x-icon",
}

# 自定义背景图：只允许这几类位图，落盘名固定为 bg.<ext>
_BG_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}
_BG_MAX_BYTES = 24 * 1024 * 1024


def _log(msg: str) -> None:
    """把请求层异常写进 nova.log，窗口版程序没有控制台，只有这里能看到原因。"""
    try:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(paths.log_path(), "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (stamp, msg))
    except Exception:  # noqa: BLE001
        pass


def _about(store) -> dict:
    """关于页需要的全部事实：版本、构建时间、目录、授权状态。"""
    settings = store.data.get("settings") or {}
    ok, name, _why = lic.parse(settings.get("license_code") or "")
    return {
        "version": meta.VERSION,
        "channel": meta.CHANNEL,
        "build": meta.build_stamp(),
        "edition": "pro" if ok else "standard",
        "licensee": name if ok else "",
        "app_dir": paths.app_dir(),
        "data_dir": paths.data_dir(),
        "frozen": bool(getattr(sys, "frozen", False)),
        "pid": os.getpid(),
    }


def _folder_list() -> list:
    """文件夹页：用户自己的常用目录 + 各个盘根，点一下直接在资源管理器里打开。"""
    home = os.path.expanduser("~")
    out = []
    for label, rel in (
        ("桌面", "Desktop"),
        ("下载", "Downloads"),
        ("文档", "Documents"),
        ("图片", "Pictures"),
        ("视频", "Videos"),
        ("音乐", "Music"),
        ("OneDrive", "OneDrive"),
    ):
        p = os.path.join(home, rel)
        if os.path.isdir(p):
            out.append({"label": label, "path": p, "kind": "home"})
    for letter in ("C", "D", "E", "F", "G", "H"):
        p = letter + ":\\"
        if os.path.isdir(p):
            out.append({"label": letter + ": 盘", "path": p, "kind": "drive"})
    return out


def _bg_path() -> str:
    """数据目录下已经存着的背景图（按 bg.* 找，找不到就空串）。"""
    d = paths.data_dir()
    try:
        for name in os.listdir(d):
            stem, ext = os.path.splitext(name)
            if stem == "bg" and ext.lower() in _BG_MIME:
                return os.path.join(d, name)
    except OSError:
        return ""
    return ""


def _drop_background() -> bool:
    d = paths.data_dir()
    removed = False
    try:
        for name in os.listdir(d):
            stem, ext = os.path.splitext(name)
            if stem == "bg" and ext.lower() in _BG_MIME:
                try:
                    os.remove(os.path.join(d, name))
                    removed = True
                except OSError:
                    pass
    except OSError:
        return False
    return removed


def _save_background(payload: dict) -> tuple:
    """接收页面读出来的图片（base64），写到数据目录，返回 (json, status)。"""
    import base64
    import binascii

    raw = (payload.get("data") or "").strip()
    ext = ("." + (payload.get("ext") or "png").strip().lstrip(".")).lower()
    if ext not in _BG_MIME:
        ext = ".png"
    if not raw:
        return {"ok": False, "error": "empty"}, 400
    if raw.startswith("data:"):
        raw = raw.split(",", 1)[-1]
    try:
        blob = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        return {"ok": False, "error": "decode"}, 400
    if not blob:
        return {"ok": False, "error": "empty"}, 400
    if len(blob) > _BG_MAX_BYTES:
        return {"ok": False, "error": "too large"}, 413
    _drop_background()
    target = os.path.join(paths.data_dir(), "bg" + ext)
    try:
        with open(target, "wb") as fh:
            fh.write(blob)
    except OSError as exc:
        return {"ok": False, "error": str(exc)}, 500
    return {"ok": True, "name": os.path.basename(target), "bytes": len(blob)}, 200


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    engine = None
    on_shutdown = None

    def log_message(self, fmt, *args):  # silence
        pass

    # ----------------------------------------------------------------- helpers
    def _json(self, payload, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _bytes(self, data: bytes, mime: str, cache: str = "no-store") -> None:
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(data)

    def _stream_file(self, info: dict) -> None:
        """按 Range 把媒体文件切块发出去（206），拖进度条时不重下整个文件。"""
        p = info["path"]
        total = int(info["size"])
        mime = info["mime"]
        start, end, status = 0, total - 1, 200
        rng = (self.headers.get("Range") or "").strip()
        if rng.startswith("bytes="):
            try:
                spec = rng[6:].split(",")[0].strip()
                a, _, b = spec.partition("-")
                if a:
                    start = int(a)
                    end = int(b) if b else total - 1
                else:
                    start = max(0, total - int(b))
                    end = total - 1
                start = max(0, min(start, total - 1))
                end = max(start, min(end, total - 1))
                status = 206
            except Exception:  # noqa: BLE001
                start, end, status = 0, total - 1, 200
        length = end - start + 1
        try:
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            if status == 206:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, total))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            with open(p, "rb") as fh:
                fh.seek(start)
                left = length
                while left > 0:
                    chunk = fh.read(min(262144, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (OSError, ValueError):
            # 用户切歌 / 关播放器都会让对端直接断开，属正常
            self.close_connection = True

    def _body(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0:
                return {}
            raw = self.rfile.read(n)
            return json.loads(raw.decode("utf-8")) or {}
        except Exception:
            return {}

    # ----------------------------------------------------------------- routes
    def do_GET(self):  # noqa: N802
        u = urlparse(self.path)
        q = parse_qs(u.query)
        path = unquote(u.path)

        if path.startswith("/api/"):
            if path == "/api/bootstrap":
                return self._json(self.engine.snapshot())
            if path == "/api/meta":
                snap = self.engine.snapshot()
                return self._json({"meta": snap["meta"], "events": snap["state"]["events"][:6]})
            if path == "/api/health":
                return self._json({"ok": True, "pid": os.getpid(), "uptime": int(time.time()), "rev": self.engine.revision})
            if path == "/api/audio/status":
                try:
                    return self._json(audiofix.status())
                except Exception:  # noqa: BLE001
                    return self._json({"ok": False, "error": "audio status failed"}, 500)
            if path == "/api/hifi/state":
                return self._json(hifi.ENGINE.state())
            if path == "/api/hifi/capability":
                try:
                    return self._json(hifi.capability())
                except Exception:  # noqa: BLE001
                    return self._json({"ok": False, "reason": "独占通道不可用"})
            if path == "/api/about":
                return self._json(_about(self.engine.store))
            if path == "/api/changelog":
                return self._json({"ok": True, "current": meta.VERSION, "releases": changelog.RELEASES})
            if path == "/api/icon":
                app_id = (q.get("id") or [""])[0]
                if app_id.startswith(aggregate.LIB_PREFIX) or app_id.startswith(aggregate.STM_PREFIX):
                    f = aggregate.icon_file(app_id, 256)
                else:
                    app = self.engine.by_id.get(app_id)
                    if not app:
                        return self._json({"error": "not found"}, 404)
                    f = self.engine.icon_file(app, 256)
                try:
                    with open(f, "rb") as fh:
                        data = fh.read()
                    return self._bytes(data, "image/png", cache="public, max-age=86400")
                except OSError:
                    return self._json({"error": "icon"}, 500)
            if path == "/api/search":
                # 命令栏：一次把软件 / 我的条目 / 文件 / 页面都捞出来
                term = (q.get("q") or [""])[0]
                snap = self.engine.snapshot()
                lib_items = [a for a in snap["apps"] if a.get("mine")]
                base_apps = [a for a in snap["apps"] if not a.get("mine")]
                return self._json(aggregate.search(term, base_apps, lib_items, 18))
            if path == "/api/library":
                d = library.load()
                return self._json({"ok": True, "items": d["items"],
                                   "tags": d["tags"], "alias": d["alias"],
                                   "summary": aggregate.summary(set())})
            if path == "/api/steam":
                force = (q.get("force") or ["0"])[0] == "1"
                try:
                    return self._json({"ok": True, "games": steamlib.cached(force)})
                except Exception as exc:  # noqa: BLE001
                    return self._json({"ok": False, "error": str(exc), "games": []})
            if path == "/api/files/search":
                term = (q.get("q") or [""])[0]
                lim = int((q.get("limit") or ["20"])[0] or 20)
                return self._json({"ok": True, "items": localsearch.query(term, lim),
                                   "info": localsearch.info()})
            if path == "/api/background":
                # 自定义背景图：只认数据目录里的 bg.<ext>，文件名由后端写死，不接受页面传路径
                f = _bg_path()
                if not f or not os.path.isfile(f):
                    return self._json({"error": "no background"}, 404)
                try:
                    with open(f, "rb") as fh:
                        data = fh.read()
                except OSError:
                    return self._json({"error": "read"}, 500)
                ext = os.path.splitext(f)[1].lower()
                return self._bytes(data, _BG_MIME.get(ext, "image/png"), cache="no-store")
            if path == "/api/media":
                kind = (q.get("kind") or ["image"])[0]
                if kind not in media_mod.KINDS:
                    kind = "image"
                snap = self.engine.media.snapshot(kind)
                if not snap["items"] and not snap["meta"]["scanning"]:
                    self.engine.media.rescan_async(kind)
                return self._json(snap)
            if path == "/api/media/stream":
                # 播放器取流：必须支持 Range，否则进度条拖不动、音频起播也慢
                kind = (q.get("kind") or ["audio"])[0]
                info = self.engine.media.stream_info(kind, (q.get("id") or [""])[0])
                if not info:
                    return self._json({"error": "not found"}, 404)
                return self._stream_file(info)
            if path == "/api/media/thumb":
                kind = (q.get("kind") or ["image"])[0]
                item = self.engine.media.get(kind, (q.get("id") or [""])[0])
                if not item:
                    return self._json({"error": "not found"}, 404)
                f = media_mod.thumb_path(item, 320)
                if not f:
                    return self._json({"error": "no thumb"}, 404)
                try:
                    with open(f, "rb") as fh:
                        data = fh.read()
                except OSError:
                    return self._json({"error": "read"}, 500)
                return self._bytes(data, "image/jpeg", cache="public, max-age=86400")
            if path == "/api/folders":
                return self._json({"items": _folder_list()})
            # ---------------- 软件内的文件浏览与预览 ----------------
            if path == "/api/fs/list":
                return self._json(fsview.listing((q.get("path") or [""])[0]))
            if path == "/api/fs/drives":
                return self._json({"ok": True, "drives": fsview.drives()})
            if path == "/api/fs/places":
                return self._json({"ok": True, "places": fsview.places()})
            if path == "/api/audio/info":
                target = (q.get("path") or [""])[0]
                if not target:
                    item = self.engine.media.get("audio", (q.get("id") or [""])[0])
                    target = (item or {}).get("path") or ""
                if not target or not os.path.exists(target):
                    return self._json({"error": "not found"}, 404)
                return self._json(audioprobe.probe(target) or {"error": "unreadable"})
            if path == "/api/fs/info":
                info = fsview.info((q.get("path") or [""])[0])
                if not info:
                    return self._json({"error": "not found"}, 404)
                return self._json({"ok": "error" not in info, **info})
            if path == "/api/fs/raw":
                # 原图/原片直接给字节：4K 图就按 4K 显示，不等缩略图
                info = fsview.info((q.get("path") or [""])[0])
                if not info or info.get("error"):
                    return self._json({"error": "not found"}, 404)
                return self._stream_file(info)
            if path == "/api/fs/thumb":
                f = fsview.thumb(
                    (q.get("path") or [""])[0],
                    int((q.get("w") or ["320"])[0] or 320),
                )
                if not f:
                    return self._json({"error": "no thumb"}, 404)
                try:
                    with open(f, "rb") as fh:
                        data = fh.read()
                except OSError:
                    return self._json({"error": "read"}, 500)
                return self._bytes(data, "image/jpeg", cache="public, max-age=86400")
            if path == "/api/docs":
                # 文档库：只读缓存快照，扫描永远是后台线程干的事
                # ?meta=1 只要统计数字（开机填侧栏计数用，不传整张表，省流量也省内存）
                if (q.get("scan") or [""])[0] == "1":
                    self.engine.docs.rescan_async("ui")
                snap = self.engine.docs.snapshot()
                if (q.get("meta") or [""])[0] == "1":
                    return self._json({"meta": snap["meta"]})
                return self._json(snap)
            if path == "/api/window/geometry":
                # 诊断用：宿主客户区 / 子窗口矩形 / 页面矩形，三者对齐才算「页面铺满窗口」
                geo = {}
                try:
                    geo = win32.window_geometry()
                except Exception as exc:  # noqa: BLE001
                    geo = {"error": str(exc)}
                return self._json({"ok": bool(geo), "geometry": geo})
            if path == "/api/storage/drives":
                return self._json({"ok": True, "drives": storage.drives()})
            if path == "/api/desk/scan":
                return self._json(desk.scan())
            if path == "/api/storage/state":
                q = parse_qs(urlparse(self.path).query)
                target = unquote((q.get("path") or [""])[0])
                return self._json(storage.state(target))
            if path == "/api/storage/volume":
                q = parse_qs(urlparse(self.path).query)
                drive = (q.get("drive") or [""])[0]
                return self._json(storage.volume_status(drive))
            return self._json({"error": "unknown endpoint"}, 404)

        return self._static(path)

    def do_POST(self):  # noqa: N802
        # 任何一条 API 抛异常都绝不能变成「连接被直接掐断」：统一兜住，留痕并回 500
        try:
            self._post()
        except BaseException as exc:  # noqa: BLE001
            import traceback

            _log("POST %s failed: %s\n%s" % (self.path, exc, traceback.format_exc()))
            try:
                self._json({"ok": False, "error": str(exc)}, 500)
            except Exception:  # noqa: BLE001
                pass

    def _post(self):
        u = urlparse(self.path)
        path = u.path
        body = self._body()
        eng = self.engine

        if path == "/api/launch":
            admin = bool(body.get("admin"))
            pick = (body.get("path") or "").strip()
            if pick:
                # 用户在候选列表里选定了路径：先写回记录，再按正常流程启动
                fixed = eng.relink(body.get("id") or "", pick)
                if not fixed.get("ok"):
                    return self._json(fixed)
            result = eng.launch(body.get("id") or "", admin=admin)
            return self._json(result)
        if path == "/api/pick":
            kind = body.get("kind") or "file"
            if kind == "folder":
                return self._json({"ok": True, "path": win32.pick_dir(body.get("title") or "选择文件夹")})
            pairs = body.get("filter") or None
            return self._json({"ok": True, "path": win32.pick_file(body.get("title") or "选择文件", pairs)})
        if path == "/api/library/add":
            res = library.add(body.get("kind") or "", body.get("name") or "",
                              body.get("target") or "", body.get("args") or "",
                              body.get("cwd") or "", body.get("cat") or "",
                              body.get("note") or "", body.get("items") or [],
                              body.get("appid") or "")
            return self._json(res)
        if path == "/api/library/update":
            return self._json(library.update(body.get("id") or "", body.get("patch") or {}))
        if path == "/api/library/remove":
            return self._json(library.remove(body.get("id") or ""))
        if path == "/api/library/tag":
            return self._json(library.set_tags(body.get("id") or "", body.get("tags") or []))
        if path == "/api/library/alias":
            return self._json(library.set_alias(body.get("id") or "", body.get("alias") or ""))
        if path == "/api/library/run":
            return self._json(aggregate.launch(body.get("id") or "", eng))
        if path == "/api/action/terminal":
            return self._json(eng.open_terminal(body.get("path") or ""))
        if path == "/api/action/uninstall":
            return self._json(eng.uninstall(body.get("id") or ""))
        if path == "/api/files/reindex":
            localsearch.build()
            return self._json({"ok": True, "info": localsearch.info()})
        if path == "/api/steam/rescan":
            try:
                return self._json({"ok": True, "games": steamlib.cached(True)})
            except Exception as exc:  # noqa: BLE001
                return self._json({"ok": False, "error": str(exc)})
        if path == "/api/shell":
            return self._json(shellrun.run(str(body.get("cmd") or ""),
                                          cwd=str(body.get("cwd") or ""),
                                          timeout=int(body.get("timeout") or 60)))
        if path == "/api/pin":
            state = eng.store.toggle_pin(body.get("id") or "")
            return self._json({"ok": True, "pinned": state})
        if path == "/api/hide":
            state = eng.store.toggle_hidden(body.get("id") or "")
            return self._json({"ok": True, "hidden": state})
        if path == "/api/rescan":
            eng.scan_async("manual")
            return self._json({"ok": True, "scanning": True})
        if path == "/api/docs/rescan":
            eng.docs.rescan_async("manual")
            return self._json({"ok": True, "scanning": True})
        if path == "/api/doc/open":
            return self._json(eng.docs.open_doc(body.get("id") or ""))
        if path == "/api/doc/reveal":
            return self._json(eng.docs.reveal_doc(body.get("id") or ""))
        if path == "/api/media/rescan":
            kind = body.get("kind") or "image"
            if kind not in media_mod.KINDS:
                kind = "image"
            self.engine.media.rescan_async(kind)
            return self._json({"ok": True})
        if path == "/api/media/open":
            return self._json(self.engine.media.open(body.get("kind") or "image", body.get("id") or ""))
        if path == "/api/media/reveal":
            return self._json(self.engine.media.reveal(body.get("kind") or "image", body.get("id") or ""))
        if path == "/api/folder/open":
            target = body.get("path") or ""
            if not target or not os.path.isdir(target):
                return self._json({"ok": False, "error": "目录不存在"})
            try:
                os.startfile(os.path.normpath(target))  # noqa: S606
                return self._json({"ok": True, "path": target})
            except OSError as exc:
                return self._json({"ok": False, "error": str(exc)})
        if path == "/api/fs/open":
            # 兜底出口：只在页面内核确实播不了/看不了时才走系统程序
            target = fsview._clean(body.get("path") or "")  # noqa: SLF001
            if not target or not os.path.exists(target):
                return self._json({"ok": False, "error": "文件不存在"})
            try:
                os.startfile(target)  # noqa: S606
                return self._json({"ok": True, "path": target})
            except OSError as exc:
                return self._json({"ok": False, "error": str(exc)})
        if path == "/api/fs/reveal":
            target = fsview._clean(body.get("path") or "")  # noqa: SLF001
            if not target:
                return self._json({"ok": False, "error": "路径无效"})
            return self._json({"ok": win32.open_containing_folder(target)})
        if path == "/api/icons/repair":
            ids = body.get("ids") or None
            if isinstance(ids, str):
                ids = [ids]
            return self._json(eng.repair_icons(ids, redo_all=bool(body.get("all"))))
        if path == "/api/custom/section":
            try:
                name = body.get("name")
                sid = body.get("id") or ""
                kind = body.get("kind") or "app"
                if sid:
                    ok = eng.store.section_update(sid, name, bool(body.get("delete")), kind)
                    return self._json({"ok": ok, "custom": eng.store.custom()})
                new_id = eng.store.section_add(name or "", kind)
                return self._json({"ok": bool(new_id), "id": new_id, "custom": eng.store.custom()})
            except Exception as exc:  # noqa: BLE001
                _log("custom/section failed: %r" % (exc,))
                return self._json({"ok": False, "reason": "custom", "detail": repr(exc)}, 500)
        if path == "/api/custom/cat":
            try:
                name = body.get("name")
                cid = body.get("id") or ""
                kind = body.get("kind") or "app"
                if cid:
                    ok = eng.store.cat_update(cid, name, bool(body.get("delete")), kind)
                    return self._json({"ok": ok, "custom": eng.store.custom()})
                new_id = eng.store.cat_add(body.get("sid") or "", name or "", kind)
                return self._json({"ok": bool(new_id), "id": new_id, "custom": eng.store.custom()})
            except Exception as exc:  # noqa: BLE001
                _log("custom/cat failed: %r" % (exc,))
                return self._json({"ok": False, "reason": "custom", "detail": repr(exc)}, 500)
        if path == "/api/custom/fold":
            # 图片 / 视频 / 音频 / 文档里的自建文件夹：平铺、不分组，一个语义搞定增删改
            try:
                kind = body.get("kind") or "media"
                op = body.get("op") or "add"
                cid = body.get("id") or ""
                if op == "add":
                    new_id = eng.store.cat_add(eng.store.root_section(kind), body.get("name") or "", kind)
                    return self._json({"ok": bool(new_id), "id": new_id, "custom": eng.store.custom()})
                if op in ("del", "rename"):
                    ok = eng.store.cat_update(cid, body.get("name"), op == "del", kind)
                    return self._json({"ok": ok, "custom": eng.store.custom()})
                return self._json({"ok": False, "reason": "op"}, 400)
            except Exception as exc:  # noqa: BLE001
                _log("custom/fold failed: %r" % (exc,))
                return self._json({"ok": False, "reason": "custom", "detail": repr(exc)}, 500)
        if path == "/api/custom/link":
            # 把某个条目（软件/图片/视频/音频/文档）归到自定义分类
            try:
                kind = body.get("kind") or "app"
                eng.store.set_app_cats(body.get("id") or "", body.get("cats") or [], kind)
                with eng.lock:
                    eng.revision += 1
                return self._json({"ok": True, "custom": eng.store.custom()})
            except Exception as exc:  # noqa: BLE001
                _log("custom/link failed: %r" % (exc,))
                return self._json({"ok": False, "reason": "custom", "detail": repr(exc)}, 500)
        if path == "/api/app/cat":
            # 拖拽归类：把某个应用手动归到指定分类（cat 为空 = 恢复自动判定）
            app_id = (body or {}).get("id") or ""
            if not eng.by_id.get(app_id):
                return self._json({"ok": False, "reason": "no-app"}, 404)
            over = eng.store.set_app_cat(app_id, (body or {}).get("cat") or "")
            with eng.lock:
                eng.revision += 1
            return self._json({"ok": True, "cat": over.get(app_id) or ""})
        if path == "/api/app/cats":
            eng.store.set_app_cats(body.get("id") or "", body.get("cats") or [])
            with eng.lock:
                eng.revision += 1
            return self._json({"ok": True, "custom": eng.store.custom()})
        if path == "/api/settings":
            settings = eng.store.update_settings(body or {})
            if "theme" in (body or {}):
                try:
                    win32.apply_caption_theme(settings.get("theme") or "dawn")
                except Exception:  # noqa: BLE001
                    pass
            return self._json({"ok": True, "settings": settings})
        if path == "/api/window/theme":
            theme = (body or {}).get("theme") or "dawn"
            ok = False
            try:
                ok = win32.apply_caption_theme(theme)
            except Exception:  # noqa: BLE001
                ok = False
            return self._json({"ok": ok, "theme": theme})
        if path == "/api/perf":
            _log(
                "perf probe: fps={0} frames={1} p95={2}ms theme={3}".format(
                    body.get("fps"), body.get("frames"), body.get("p95"), body.get("theme")
                )
            )
            return self._json({"ok": True})
        if path == "/api/window/chrome":
            # 页面报「网页可见区尺寸（物理像素）」，据此把浏览器自绘标题栏从窗口上裁掉，
            # 并让裁剪区严格等于页面视口 → 窗口四周不会多出 1px 的窗框底色
            try:
                viewport = int((body or {}).get("viewport") or 0)
                viewport_w = int((body or {}).get("viewport_w") or 0)
            except Exception:  # noqa: BLE001
                viewport, viewport_w = 0, 0
            inset = 0
            try:
                inset = win32.set_viewport_px(viewport, viewport_w)
            except Exception:  # noqa: BLE001
                inset = 0
            return self._json({"ok": True, "inset": inset})
        if path == "/api/window/geometry":
            # 诊断用：宿主客户区 / 子窗口矩形 / 页面矩形，三者对齐才算「页面铺满窗口」
            geo = {}
            try:
                geo = win32.window_geometry()
            except Exception as exc:  # noqa: BLE001
                geo = {"error": str(exc)}
            return self._json({"ok": bool(geo), "geometry": geo})
        if path == "/api/window/sync":
            ok = False
            try:
                ok = win32.apply_window_region(force=True)
            except Exception:  # noqa: BLE001
                ok = False
            return self._json({"ok": ok, "geometry": win32.window_geometry()})
        if path == "/api/window/verify":
            # 重测一次窗框 → 贴回去 → 回报「页面四边 == 客户区四边」的实测值
            result = {}
            try:
                result = win32.verify_window()
            except Exception as exc:  # noqa: BLE001
                result = {"ok": False, "error": str(exc)}
            return self._json({"ok": bool(result.get("ok")), "verify": result})
        if path == "/api/window/action":
            action = (body or {}).get("action") or ""
            ok = False
            try:
                ok = win32.window_action(action)
            except Exception:  # noqa: BLE001
                ok = False
            return self._json({"ok": ok, "action": action})
        if path == "/api/audio/heal":
            try:
                return self._json(audiofix.heal(float(body.get("peak") or 0.0003)))
            except Exception:  # noqa: BLE001
                return self._json({"ok": False, "healed": []}, 500)
        if path == "/api/hifi/open":
            p = body.get("path") or ""
            if not p or not os.path.isfile(p):
                return self._json({"ok": False, "reason": "找不到这个音频文件"}, 404)
            try:
                return self._json(hifi.ENGINE.open(p, bool(body.get("autoplay"))))
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "reason": "独占打开失败：%s" % e}, 500)
        if path == "/api/hifi/ctl":
            try:
                return self._json(hifi.ENGINE.ctl(body.get("action") or "", body.get("sec")))
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "error": str(e)}, 500)
        if path == "/api/hifi/volume":
            try:
                return self._json(hifi.ENGINE.volume(body.get("volume")))
            except Exception:  # noqa: BLE001
                return self._json({"ok": False}, 500)
        if path == "/api/reveal":
            app = eng.by_id.get(body.get("id") or "")
            if not app:
                return self._json({"ok": False}, 404)
            target = app.get("exe") or app.get("install_dir") or app.get("lnk") or ""
            return self._json({"ok": win32.open_containing_folder(target)})
        if path == "/api/storage/list":
            return self._json(storage.list_dir(body.get("path") or "", float(body.get("budget") or 15), bool(body.get("force"))))
        if path == "/api/desk/clean":
            return self._json(desk.clean(body.get("paths") or []))
        if path == "/api/storage/suggest":
            return self._json(storage.suggest(force=bool(body.get("force"))))
        if path == "/api/storage/volume/scan":
            return self._json(storage.volume_scan(body.get("drive") or "", bool(body.get("force"))))
        if path == "/api/storage/drop_volume":
            storage.drop_volume(body.get("drive") or "")
            return self._json({"ok": True})
        if path == "/api/storage/find":
            return self._json(storage.find_items(body.get("drive") or "", body.get("q") or ""))
        if path == "/api/storage/delete":
            return self._json(storage.delete_paths(body.get("paths") or []))
        if path == "/api/storage/know":
            return self._json(storage.know(body.get("name") or "", body.get("path") or ""))
        if path == "/api/open_url":
            url = body.get("url") or ""
            if not re.match(r"^https?://", url):
                return self._json({"ok": False, "error": "只打开 http/https 链接"}, 400)
            try:
                os.startfile(url)  # noqa: S606 - 用户点了"在浏览器里搜"
                return self._json({"ok": True})
            except Exception as exc:
                return self._json({"ok": False, "error": str(exc)}, 500)
        if path == "/api/background/clear":
            removed = _drop_background()
            settings = eng.store.update_settings({"bg_image": "", "bg_kind": "none"})
            return self._json({"ok": removed, "settings": settings})
        if path == "/api/background":
            res, status = _save_background(body or {})
            if res.get("ok"):
                res["settings"] = eng.store.update_settings(
                    {"bg_image": res.get("name") or "", "bg_kind": "image"}
                )
            return self._json(res, status)
        if path == "/api/storage/clean":
            return self._json(storage.clean(body.get("ids") or []))
        if path == "/api/storage/open":
            return self._json({"ok": storage.open_folder(body.get("path") or "")})
        if path == "/api/shutdown":
            self._json({"ok": True})
            if self.on_shutdown:
                threading.Thread(target=self.on_shutdown, daemon=True).start()
            return
        if path == "/api/license/activate":
            code = str((body or {}).get("code") or "")
            ok, name, why = lic.parse(code)
            if not ok:
                return self._json({"ok": False, "error": why}, 400)
            self.engine.store.update_settings({"license_code": code.strip(), "license_name": name})
            return self._json({"ok": True, "about": _about(self.engine.store)})
        if path == "/api/license/reset":
            self.engine.store.update_settings({"license_code": "", "license_name": ""})
            return self._json({"ok": True, "about": _about(self.engine.store)})
        if path == "/api/update/pick":
            # 原生「打开文件」对话框：页面里的 <input type=file> 给不了真实路径
            try:
                picked = win32.pick_file("选择 Nova 更新包", [("Nova 更新包", "*.zip"), ("所有文件", "*.*")])
            except Exception as exc:  # noqa: BLE001
                _log("pick_file failed: %s" % exc)
                return self._json({"ok": False, "error": "无法打开文件对话框"}, 500)
            if not picked:
                return self._json({"ok": False, "cancelled": True})
            return self._json({"ok": True, "path": picked, "inspect": updater.inspect(picked)})
        if path == "/api/update/inspect":
            return self._json(updater.inspect(str((body or {}).get("path") or "")))
        if path == "/api/update/check":
            force = bool((body or {}).get("force"))
            return self._json(updater.check_online(force=force))
        if path == "/api/update/fetch":
            url = str((body or {}).get("url") or "")
            res = updater.fetch(url)
            self._json(res, 200 if res.get("ok") else 400)
            if res.get("ok"):
                def _restart_dl():
                    time.sleep(1.2)
                    if self.on_shutdown:
                        self.on_shutdown()
                threading.Thread(target=_restart_dl, daemon=True).start()
            return
        if path == "/api/update/apply":
            res = updater.apply(str((body or {}).get("path") or ""))
            self._json(res if res.get("ok") else res, 200 if res.get("ok") else 400)
            if res.get("ok"):
                def _restart():
                    time.sleep(1.2)
                    if self.on_shutdown:
                        self.on_shutdown()
                threading.Thread(target=_restart, daemon=True).start()
            return
        return self._json({"error": "unknown endpoint"}, 404)

    def _static(self, path: str) -> None:
        if path in ("/", ""):
            path = "/index.html"
        full = os.path.normpath(os.path.join(paths.WEB_DIR, path.lstrip("/")))
        if not full.startswith(os.path.normpath(paths.WEB_DIR)):
            return self._json({"error": "forbidden"}, 403)
        if not os.path.isfile(full):
            return self._json({"error": "not found"}, 404)
        ext = os.path.splitext(full)[1].lower()
        with open(full, "rb") as f:
            data = f.read()
        return self._bytes(data, _MIME.get(ext, "application/octet-stream"), cache="no-cache")


def serve(engine, port: int = 0) -> ThreadingHTTPServer:
    Handler.engine = engine
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    t = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
    t.start()
    return httpd
